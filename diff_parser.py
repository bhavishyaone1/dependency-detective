import json
import re
import requests

def normalize_python_package_name(name: str) -> str:
    """Normalize PyPI package names according to PEP 503 (lowercase, replace runs of [-_.] with a single -)."""
    return re.sub(r'[-_.]+', '-', name).lower()

def parse_python_dep_string(dep_str: str) -> str:
    """Extract package name from PyPI dependency specifier line (e.g. 'requests>=2.20; python_version < "3.8"')."""
    dep_str = dep_str.strip()
    if not dep_str or dep_str.startswith("#") or dep_str.startswith("-"):
        return ""
    # Filter out direct file paths and VCS URLs
    if "://" in dep_str or dep_str.startswith(".") or dep_str.startswith("/") or dep_str.startswith("\\"):
        return ""
    # Remove inline comments
    if " #" in dep_str:
        dep_str = dep_str.split(" #")[0].strip()
    # Match package name at the beginning of the specifier
    m = re.match(r'^([a-zA-Z0-9_\-\.]+)', dep_str)
    if m:
        # Strip extras like [security] if present
        name = m.group(1).split("[")[0].strip()
        return name.lower()
    return ""

def parse_requirements(content: str) -> set:
    """Parse requirements.txt content and return set of package names."""
    packages = set()
    for line in content.splitlines():
        name = parse_python_dep_string(line)
        if name:
            packages.add(normalize_python_package_name(name))
    return packages

def parse_pyproject_toml(content: str) -> set:
    """Parse pyproject.toml content and return set of package names."""
    packages = set()
    try:
        import tomllib  # Available in Python 3.11+
        data = tomllib.loads(content)
    except Exception:
        try:
            import toml
            data = toml.loads(content)
        except Exception:
            return parse_pyproject_heuristics(content)

    # 1. PEP 621 dependencies (standard pyproject.toml)
    project = data.get("project", {})
    if isinstance(project, dict):
        deps = project.get("dependencies", [])
        if isinstance(deps, list):
            for dep in deps:
                name = parse_python_dep_string(dep)
                if name:
                    packages.add(normalize_python_package_name(name))
        opt_deps = project.get("optional-dependencies", {})
        if isinstance(opt_deps, dict):
            for group_list in opt_deps.values():
                if isinstance(group_list, list):
                    for dep in group_list:
                        name = parse_python_dep_string(dep)
                        if name:
                            packages.add(normalize_python_package_name(name))

    # 2. Poetry dependencies
    tool = data.get("tool", {})
    if isinstance(tool, dict):
        poetry = tool.get("poetry", {})
        if isinstance(poetry, dict):
            deps = poetry.get("dependencies", {})
            if isinstance(deps, dict):
                for pkg in deps.keys():
                    if pkg.lower() != "python":
                        packages.add(normalize_python_package_name(pkg))
            dev_deps = poetry.get("dev-dependencies", {})
            if isinstance(dev_deps, dict):
                for pkg in dev_deps.keys():
                    packages.add(normalize_python_package_name(pkg))
            groups = poetry.get("group", {})
            if isinstance(groups, dict):
                for group_data in groups.values():
                    if isinstance(group_data, dict):
                        group_deps = group_data.get("dependencies", {})
                        if isinstance(group_deps, dict):
                            for pkg in group_deps.keys():
                                packages.add(normalize_python_package_name(pkg))
    return packages

def parse_pyproject_heuristics(content: str) -> set:
    """Heuristic fallback parser for pyproject.toml if TOML libraries are unavailable."""
    packages = set()
    in_dependencies = False
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("["):
            sec = line.lower()
            if "dependencies" in sec:
                in_dependencies = True
            else:
                in_dependencies = False
            continue
        if in_dependencies:
            m = re.match(r'^["\']?([a-zA-Z0-9_\-\.]+)(?:\[[^\]]+\])?["\']?\s*=', line)
            if m:
                pkg = m.group(1).lower()
                if pkg != "python":
                    packages.add(normalize_python_package_name(pkg))
            m_list = re.match(r'^["\']([a-zA-Z0-9_\-\.]+)(?:\[[^\]]+\])?[^"\']*["\']\s*,?$', line)
            if m_list:
                pkg = m_list.group(1).lower()
                packages.add(normalize_python_package_name(pkg))
    return packages

def extract_npm_dependencies(manifest_content: str) -> set:
    """Extract npm package names from package.json dependencies, filtering out workspace, file, or git links."""
    packages = set()
    if not manifest_content:
        return packages
    try:
        data = json.loads(manifest_content)
        deps = {}
        d = data.get("dependencies")
        if isinstance(d, dict):
            deps.update(d)
        dev = data.get("devDependencies")
        if isinstance(dev, dict):
            deps.update(dev)
        
        for pkg, spec in deps.items():
            if not spec:
                continue
            spec_str = str(spec).strip().lower()
            # Filter out local workspace, file links, or git references
            is_local_or_git = any(spec_str.startswith(p) for p in [
                "file:", "link:", "git:", "git+", "http:", "https:", "workspace:", "github:"
            ])
            if not is_local_or_git:
                packages.add(pkg.strip())
    except Exception:
        pass
    return packages

def get_raw_file_content(owner: str, repo: str, path: str, ref: str, token: str) -> str:
    """Fetch raw file content from GitHub repository contents API."""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
    headers = {
        "Accept": "application/vnd.github.v3.raw",
    }
    if token:
        headers["Authorization"] = f"token {token}"
    params = {"ref": ref}
    r = requests.get(url, headers=headers, params=params, timeout=15)
    if r.status_code == 200:
        return r.text
    elif r.status_code == 404:
        return ""
    else:
        r.raise_for_status()
        return ""

def get_new_dependencies(owner: str, repo: str, pr_num: int, token: str) -> dict:
    """
    Parse pull request changes and return a dict of newly added dependencies per ecosystem.
    Example return: {"npm": ["moment"], "pypi": ["requests"]}
    """
    url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}"
    headers = {}
    if token:
        headers["Authorization"] = f"token {token}"
        
    r = requests.get(url, headers=headers, timeout=15)
    r.raise_for_status()
    pr_data = r.json()
    base_sha = pr_data["base"]["sha"]
    head_sha = pr_data["head"]["sha"]
    
    files_url = f"https://api.github.com/repos/{owner}/{repo}/pulls/{pr_num}/files"
    r_files = requests.get(files_url, headers=headers, timeout=15)
    r_files.raise_for_status()
    files_data = r_files.json()
    
    result = {"npm": set(), "pypi": set()}
    
    for f in files_data:
        filename = f["filename"]
        status = f["status"]
        if status == "deleted":
            continue
            
        basename = filename.split("/")[-1]
        if basename == "package.json":
            base_content = get_raw_file_content(owner, repo, filename, base_sha, token)
            head_content = get_raw_file_content(owner, repo, filename, head_sha, token)
            
            base_deps = extract_npm_dependencies(base_content)
            head_deps = extract_npm_dependencies(head_content)
            
            new_npm = head_deps - base_deps
            result["npm"].update(new_npm)
            
        elif basename == "requirements.txt":
            base_content = get_raw_file_content(owner, repo, filename, base_sha, token)
            head_content = get_raw_file_content(owner, repo, filename, head_sha, token)
            
            base_pkgs = parse_requirements(base_content) if base_content else set()
            head_pkgs = parse_requirements(head_content) if head_content else set()
            
            new_pypi = head_pkgs - base_pkgs
            result["pypi"].update(new_pypi)
            
        elif basename == "pyproject.toml":
            base_content = get_raw_file_content(owner, repo, filename, base_sha, token)
            head_content = get_raw_file_content(owner, repo, filename, head_sha, token)
            
            base_pkgs = parse_pyproject_toml(base_content) if base_content else set()
            head_pkgs = parse_pyproject_toml(head_content) if head_content else set()
            
            new_pypi = head_pkgs - base_pkgs
            result["pypi"].update(new_pypi)
            
    return {k: list(v) for k, v in result.items()}
