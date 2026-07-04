import json

# Shared session variables to hold telemetry data
PACKAGES = {}
REPOS = {}
PKG_TO_REPO = {}

def track_tool_output(name: str, args: dict, result_str: str):
    """Parse tool output and track telemetry data."""
    if not result_str:
        return
    try:
        data = json.loads(result_str)
        if "error" in data:
            return
        
        if name == "registry_lookup":
            pkg = data.get("package_name")
            if not pkg:
                return
            d_val = data.get("downloads_last_month")
            try:
                if d_val and d_val != "Unknown":
                    d_val = int(d_val)
            except Exception:
                pass
                
            if pkg not in PACKAGES:
                PACKAGES[pkg] = {}
            PACKAGES[pkg].update({
                "version": data.get("latest_version"),
                "license": data.get("license") or "Unknown",
                "downloads": d_val,
                "deps": data.get("direct_dependencies_count"),
                "ecosystem": data.get("ecosystem"),
            })
            repo_info = data.get("github_repo")
            if repo_info and repo_info.get("owner") and repo_info.get("repo"):
                owner = repo_info["owner"]
                repo = repo_info["repo"]
                full_name = f"{owner}/{repo}".lower()
                PKG_TO_REPO[pkg] = full_name
                
        elif name == "vulnerability_check":
            pkg = data.get("package_name")
            if not pkg:
                return
            if pkg not in PACKAGES:
                PACKAGES[pkg] = {}
            PACKAGES[pkg]["vulns"] = data.get("vulnerability_count", 0)
            PACKAGES[pkg]["highest_severity"] = data.get("highest_severity", "NONE")
            
        elif name == "github_activity":
            owner = data.get("owner")
            repo = data.get("repo")
            if not owner or not repo:
                return
            full_name = f"{owner}/{repo}".lower()
            REPOS[full_name] = {
                "stars": data.get("stars", 0),
                "forks": data.get("forks", 0),
                "issues": data.get("open_issues_count", 0),
                "commits_90d": data.get("recent_commits_last_90_days", 0),
                "oldest_issue_days": data.get("oldest_open_issue", {}).get("age_days"),
                "last_commit": data.get("last_commit_date"),
                "is_archived": data.get("is_archived", False)
            }
    except Exception:
        pass
