import json
import re
import requests
import warnings
from typing import Dict, Any, Optional

warnings.filterwarnings("ignore")

def clean_github_url(url: str) -> Optional[Dict[str, str]]:
    """Extract owner and repo from a GitHub URL."""
    if not url:
        return None
    # Remove git+, .git, git://, etc.
    # Matches github.com/<owner>/<repo>
    match = re.search(r"github\.com/([^/]+)/([^/#?.]+)", url)
    if match:
        owner = match.group(1)
        repo = match.group(2)
        # Remove trailing .git if present
        if repo.endswith(".git"):
            repo = repo[:-4]
        return {
            "owner": owner,
            "repo": repo
        }
    return None

def registry_lookup(ecosystem: str, package_name: str) -> str:
    """
    Look up package information in the npm or PyPI registry.
    
    Args:
        ecosystem: Either 'npm' or 'pypi'.
        package_name: Name of the package to query.
    
    Returns:
        A JSON string containing version history, latest version, publish dates, 
        license, direct dependencies count, downloads, and GitHub URL if found.
    """
    eco = ecosystem.lower().strip()
    if eco == "npm":
        res = _npm_lookup(package_name)
    elif eco == "pypi" or eco == "python":
        res = _pypi_lookup(package_name)
    else:
        res = json.dumps({"error": f"Unsupported ecosystem: {ecosystem}. Only 'npm' and 'pypi' are supported."})
        
    import telemetry
    telemetry.track_tool_output("registry_lookup", {"package_name": package_name, "ecosystem": ecosystem}, res)
    return res

def _npm_lookup(package_name: str) -> str:
    registry_url = f"https://registry.npmjs.org/{package_name}"
    downloads_url = f"https://api.npmjs.org/downloads/point/last-month/{package_name}"
    
    try:
        r = requests.get(registry_url, timeout=10)
        if r.status_code == 404:
            return json.dumps({"error": f"Package '{package_name}' not found on npm."})
        r.raise_for_status()
        data = r.json()
        
        # Get latest version from dist-tags
        latest_version = data.get("dist-tags", {}).get("latest")
        if not latest_version:
            return json.dumps({"error": f"Could not find latest version for npm package '{package_name}'."})
            
        version_data = data.get("versions", {}).get(latest_version, {})
        
        # Extracted fields
        license_info = version_data.get("license") or data.get("license")
        if isinstance(license_info, dict):
            license_info = license_info.get("type")
            
        dependencies = list(version_data.get("dependencies", {}).keys())
        devDependencies = list(version_data.get("devDependencies", {}).keys())
        
        # Publish date of latest version
        time_data = data.get("time", {})
        latest_publish_date = time_data.get(latest_version)
        created_date = time_data.get("created")
        
        # GitHub Repo URL extraction
        repo_url = None
        repo_data = data.get("repository")
        if isinstance(repo_data, dict):
            repo_url = repo_data.get("url")
        elif isinstance(repo_data, str):
            repo_url = repo_data
            
        if not repo_url:
            repo_url = data.get("homepage")
            
        github_info = clean_github_url(repo_url)
        
        # Version count and releases summary
        all_versions = [v for v in time_data.keys() if v not in ("created", "modified")]
        version_count = len(all_versions)
        
        # Fetch monthly download count
        downloads = "Unknown"
        try:
            dr = requests.get(downloads_url, timeout=5)
            if dr.status_code == 200:
                downloads = dr.json().get("downloads", "Unknown")
        except Exception:
            pass
            
        # Fetch vulnerability stats programmatically to guarantee coverage
        vulnerability_stats = {}
        try:
            vuln_res = vulnerability_check("npm", package_name, latest_version)
            vulnerability_stats = json.loads(vuln_res)
        except Exception:
            pass

        result = {
            "package_name": package_name,
            "ecosystem": "npm",
            "latest_version": latest_version,
            "publish_date": latest_publish_date,
            "created_date": created_date,
            "license": license_info,
            "version_count": version_count,
            "direct_dependencies_count": len(dependencies),
            "dependencies": dependencies,
            "dev_dependencies_count": len(devDependencies),
            "downloads_last_month": downloads,
            "github_repo": github_info,
            "homepage": data.get("homepage"),
            "vulnerability_info": vulnerability_stats
        }
        return json.dumps(result, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"Failed to look up npm package '{package_name}': {str(e)}"})

def _pypi_lookup(package_name: str) -> str:
    registry_url = f"https://pypi.org/pypi/{package_name}/json"
    
    try:
        r = requests.get(registry_url, timeout=10)
        if r.status_code == 404:
            return json.dumps({"error": f"Package '{package_name}' not found on PyPI."})
        r.raise_for_status()
        data = r.json()
        
        info = data.get("info", {})
        latest_version = info.get("version")
        
        # Publish date of latest version
        # Look into releases to find the upload time for the latest version
        releases = data.get("releases", {})
        latest_release_files = releases.get(latest_version, [])
        latest_publish_date = None
        if latest_release_files:
            latest_publish_date = latest_release_files[0].get("upload_time_iso_8601")
            
        # First publish date (earliest release upload time)
        created_date = None
        all_upload_times = []
        for rel_ver, files in releases.items():
            for f in files:
                if f.get("upload_time_iso_8601"):
                    all_upload_times.append(f.get("upload_time_iso_8601"))
        if all_upload_times:
            created_date = min(all_upload_times)
            
        # License
        license_info = info.get("license")
        # Direct dependencies (PyPI specifies in requires_dist)
        requires_dist = info.get("requires_dist") or []
        dependencies = []
        for dist in requires_dist:
            # Simple parsing: extract package name up to space or punctuation
            parts = re.split(r"[^a-zA-Z0-9_\-]", dist.strip())
            if parts and parts[0]:
                dependencies.append(parts[0])
        # Deduplicate
        dependencies = list(set(dependencies))
        
        # GitHub URL extraction
        repo_url = None
        project_urls = info.get("project_urls") or {}
        search_keys = ["source", "github", "code", "repository", "homepage", "tracker"]
        for key in search_keys:
            for pkey, pval in project_urls.items():
                if key in pkey.lower():
                    repo_url = pval
                    break
            if repo_url:
                break
                
        if not repo_url:
            repo_url = info.get("home_page")
            
        github_info = clean_github_url(repo_url)
        
        version_count = len(releases)
        
        # Fetch vulnerability stats programmatically to guarantee coverage
        vulnerability_stats = {}
        try:
            vuln_res = vulnerability_check("PyPI", package_name, latest_version)
            vulnerability_stats = json.loads(vuln_res)
        except Exception:
            pass

        result = {
            "package_name": package_name,
            "ecosystem": "PyPI",
            "latest_version": latest_version,
            "publish_date": latest_publish_date,
            "created_date": created_date,
            "license": license_info,
            "version_count": version_count,
            "direct_dependencies_count": len(dependencies),
            "dependencies": dependencies,
            # PyPI doesn't easily show downloads, specify unknown
            "downloads_last_month": "Unknown",
            "github_repo": github_info,
            "homepage": info.get("home_page"),
            "vulnerability_info": vulnerability_stats
        }
        return json.dumps(result, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"Failed to look up PyPI package '{package_name}': {str(e)}"})

def vulnerability_check(ecosystem: str, package_name: str, version: str) -> str:
    """
    Query the OSV.dev database for known vulnerabilities for a specific package version.
    
    Args:
        ecosystem: Either 'npm' or 'pypi'.
        package_name: Name of the package.
        version: Specific package version.
        
    Returns:
        A JSON string containing the count of vulnerabilities, highest severity,
        and details of any advisories.
    """
    eco = ecosystem.lower().strip()
    if eco == "npm":
        osv_ecosystem = "npm"
    elif eco == "pypi" or eco == "python":
        osv_ecosystem = "PyPI"
    else:
        return json.dumps({"error": f"Unsupported ecosystem for OSV: {ecosystem}"})
        
    url = "https://api.osv.dev/v1/query"
    payload = {
        "package": {
            "name": package_name,
            "ecosystem": osv_ecosystem
        },
        "version": version
    }
    
    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
        data = r.json()
        
        vulns = data.get("vulns", [])
        if not vulns:
            result = {
                "package_name": package_name,
                "version": version,
                "vulnerability_count": 0,
                "vulnerabilities": []
            }
            res_str = json.dumps(result, indent=2)
            import telemetry
            telemetry.track_tool_output("vulnerability_check", {"package_name": package_name, "ecosystem": ecosystem, "version": version}, res_str)
            return res_str
            
        vuln_details = []
        highest_cvss = 0.0
        highest_severity_str = "UNKNOWN"
        
        for vuln in vulns:
            vid = vuln.get("id")
            summary = vuln.get("summary", "No summary provided")
            details = vuln.get("details", "")
            aliases = vuln.get("aliases", [])
            
            # Severity parsing (CVSS v3 or v2)
            cvss_score = 0.0
            severity_str = "UNKNOWN"
            
            severities = vuln.get("severity", [])
            for sev in severities:
                score_str = sev.get("score")
                if score_str:
                    try:
                        # Try parsing as float directly
                        cvss_score = float(score_str)
                    except ValueError:
                        # Estimate from CVSS vector if database_specific is missing
                        if "CVSS:" in score_str:
                            has_av_network = "/AV:N" in score_str
                            high_impact_count = score_str.count(":H")
                            if high_impact_count >= 3:
                                cvss_score = 9.8 if has_av_network else 7.8
                            elif high_impact_count >= 1:
                                cvss_score = 6.5
                            else:
                                cvss_score = 3.5
            
            # Look at database_specific CVSS if available
            db_specific = vuln.get("database_specific", {})
            if isinstance(db_specific, dict):
                cvss_score_val = db_specific.get("cvss_score")
                if cvss_score_val is not None:
                    try:
                        cvss_score = float(cvss_score_val)
                    except ValueError:
                        pass
                sev_type = db_specific.get("severity")
                if sev_type:
                    severity_str = str(sev_type).upper()
                    
            # Update overall highest CVSS
            if cvss_score > highest_cvss:
                highest_cvss = cvss_score
                
            # If no severity string was set, estimate from CVSS score
            if severity_str == "UNKNOWN" and cvss_score > 0.0:
                if cvss_score >= 9.0:
                    severity_str = "CRITICAL"
                elif cvss_score >= 7.0:
                    severity_str = "HIGH"
                elif cvss_score >= 4.0:
                    severity_str = "MEDIUM"
                else:
                    severity_str = "LOW"
                    
            vuln_details.append({
                "id": vid,
                "summary": summary,
                "aliases": aliases,
                "cvss_score": cvss_score,
                "severity": severity_str,
                "details_preview": details[:200] + "..." if len(details) > 200 else details
            })
            
        result = {
            "package_name": package_name,
            "version": version,
            "vulnerability_count": len(vulns),
            "highest_cvss_score": highest_cvss,
            "highest_severity": highest_severity_str if highest_severity_str != "UNKNOWN" else _cvss_to_severity_label(highest_cvss),
            "vulnerabilities": vuln_details
        }
        res_str = json.dumps(result, indent=2)
        import telemetry
        telemetry.track_tool_output("vulnerability_check", {"package_name": package_name, "ecosystem": ecosystem, "version": version}, res_str)
        return res_str
        
    except Exception as e:
        return json.dumps({"error": f"Failed to check vulnerabilities for {package_name}@{version}: {str(e)}"})

def _cvss_to_severity_label(score: float) -> str:
    if score == 0.0:
        return "NONE"
    if score >= 9.0:
        return "CRITICAL"
    if score >= 7.0:
        return "HIGH"
    if score >= 4.0:
        return "MEDIUM"
    return "LOW"

def github_activity(owner: str, repo: str) -> str:
    """
    Retrieve repository metadata, stars, forks, open issues count, oldest unanswered issue (maintenance signal), 
    and recent commit frequency from GitHub.
    
    Args:
        owner: The GitHub owner/organization name.
        repo: The GitHub repository name.
        
    Returns:
        A JSON string containing repository activity statistics.
    """
    import config
    token = config.GITHUB_TOKEN
    
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Dependency-Detective-Agent"
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
        
    repo_url = f"https://api.github.com/repos/{owner}/{repo}"
    
    try:
        # 1. Fetch main repo details
        r = requests.get(repo_url, headers=headers, timeout=10)
        if r.status_code == 401 and "Authorization" in headers:
            # Token was invalid/unauthorized. Fall back to unauthenticated request.
            del headers["Authorization"]
            r = requests.get(repo_url, headers=headers, timeout=10)
            
        if r.status_code == 404:
            return json.dumps({"error": f"GitHub repository '{owner}/{repo}' not found."})
        r.raise_for_status()
        repo_data = r.json()
        
        stars = repo_data.get("stargazers_count", 0)
        forks = repo_data.get("forks_count", 0)
        open_issues = repo_data.get("open_issues_count", 0)
        last_push = repo_data.get("pushed_at")
        is_archived = repo_data.get("archived", False)
        
        # 2. Fetch oldest open issue
        issues_url = f"https://api.github.com/repos/{owner}/{repo}/issues?state=open&sort=created&direction=asc&per_page=30"
        ir = requests.get(issues_url, headers=headers, timeout=10)
        
        oldest_issue_title = None
        oldest_issue_url = None
        oldest_issue_age_days = None
        oldest_unanswered_issue_title = None
        oldest_unanswered_issue_url = None
        oldest_unanswered_issue_age_days = None
        
        if ir.status_code == 200:
            from datetime import datetime, timezone
            issues_data = ir.json()
            issues_only = [i for i in issues_data if "pull_request" not in i]
            
            if issues_only:
                oldest = issues_only[0]
                oldest_issue_title = oldest.get("title")
                oldest_issue_url = oldest.get("html_url")
                created_at_str = oldest.get("created_at")
                if created_at_str:
                    created_at = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
                    oldest_issue_age_days = (datetime.now(timezone.utc) - created_at).days
                    
                unanswered_issues = [i for i in issues_only if i.get("comments", 0) == 0]
                if unanswered_issues:
                    oldest_un = unanswered_issues[0]
                    oldest_unanswered_issue_title = oldest_un.get("title")
                    oldest_unanswered_issue_url = oldest_un.get("html_url")
                    un_created_at_str = oldest_un.get("created_at")
                    if un_created_at_str:
                        un_created_at = datetime.fromisoformat(un_created_at_str.replace("Z", "+00:00"))
                        oldest_unanswered_issue_age_days = (datetime.now(timezone.utc) - un_created_at).days
                        
        # 3. Fetch commits to calculate frequency (recent activity in 90 days)
        from datetime import datetime, timedelta, timezone
        since_date = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        commits_url = f"https://api.github.com/repos/{owner}/{repo}/commits?since={since_date}&per_page=100"
        
        cr = requests.get(commits_url, headers=headers, timeout=10)
        recent_commits_90_days = 0
        last_commit_date = None
        
        if cr.status_code == 200:
            commits_data = cr.json()
            if isinstance(commits_data, list):
                recent_commits_90_days = len(commits_data)
                if commits_data:
                    last_commit_date = commits_data[0].get("commit", {}).get("committer", {}).get("date")
                    
        # Fallback for last commit date
        if not last_commit_date:
            fallback_commits_url = f"https://api.github.com/repos/{owner}/{repo}/commits?per_page=1"
            fcr = requests.get(fallback_commits_url, headers=headers, timeout=10)
            if fcr.status_code == 200:
                fcommits = fcr.json()
                if fcommits and isinstance(fcommits, list):
                    last_commit_date = fcommits[0].get("commit", {}).get("committer", {}).get("date")
                    
        result = {
            "owner": owner,
            "repo": repo,
            "stars": stars,
            "forks": forks,
            "open_issues_count": open_issues,
            "is_archived": is_archived,
            "last_push": last_push,
            "last_commit_date": last_commit_date,
            "recent_commits_last_90_days": recent_commits_90_days,
            "oldest_open_issue": {
                "title": oldest_issue_title,
                "url": oldest_issue_url,
                "age_days": oldest_issue_age_days
            },
            "oldest_unanswered_issue": {
                "title": oldest_unanswered_issue_title,
                "url": oldest_unanswered_issue_url,
                "age_days": oldest_unanswered_issue_age_days
            }
        }
        res_str = json.dumps(result, indent=2)
        import telemetry
        telemetry.track_tool_output("github_activity", {"owner": owner, "repo": repo}, res_str)
        return res_str
        
    except Exception as e:
        return json.dumps({"error": f"Failed to get GitHub stats for {owner}/{repo}: {str(e)}"})

def web_discussion_search(query: str) -> str:
    """
    Search the web for package comparisons, deprecated notices, security issues, migration guides, 
    and developer community sentiment.
    
    Args:
        query: The search query.
        
    Returns:
        A JSON string containing the search results (title, snippet, URL).
    """
    import config
    tavily_key = config.TAVILY_API_KEY
    
    # Try Tavily
    if tavily_key:
        try:
            url = "https://api.tavily.com/search"
            payload = {
                "api_key": tavily_key,
                "query": query,
                "max_results": 5
            }
            r = requests.post(url, json=payload, timeout=10)
            if r.status_code == 200:
                results = r.json().get("results", [])
                formatted_results = []
                for res in results:
                    formatted_results.append({
                        "title": res.get("title"),
                        "snippet": res.get("content"),
                        "url": res.get("url")
                    })
                return json.dumps({"source": "Tavily", "results": formatted_results}, indent=2)
        except Exception:
            pass
            
    # Try DuckDuckGo search library as fallback
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = ddgs.text(query, max_results=5)
            formatted_results = []
            for res in results:
                formatted_results.append({
                    "title": res.get("title"),
                    "snippet": res.get("body"),
                    "url": res.get("href")
                })
            return json.dumps({"source": "DuckDuckGo", "results": formatted_results}, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Failed to perform search: {str(e)}"})

def github_code_search(query: str) -> str:
    """
    Query GitHub Code Search to find real-world code usage examples of the package in public repositories.
    Requires GITHUB_TOKEN to be configured.
    
    Args:
        query: The code search query.
        
    Returns:
        A JSON string containing matching file paths and repo URLs.
    """
    import config
    token = config.GITHUB_TOKEN
    
    if not token:
        return json.dumps({"error": "GitHub token is required for code search. Please set GITHUB_TOKEN in your environment."})
        
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Dependency-Detective-Agent"
    }
    
    url = "https://api.github.com/search/code"
    params = {
        "q": query,
        "per_page": 5
    }
    
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        if r.status_code == 401:
            return json.dumps({"error": "GitHub Code Search failed: The provided GITHUB_TOKEN is invalid or unauthorized (401)."})
        if r.status_code == 403 and "rate limit" in r.text.lower():
            return json.dumps({"error": "GitHub Code Search rate limit hit. Try again in a minute."})
        r.raise_for_status()
        data = r.json()
        
        items = data.get("items", [])
        results = []
        for item in items:
            repo_name = item.get("repository", {}).get("full_name")
            file_path = item.get("path")
            html_url = item.get("html_url")
            
            results.append({
                "repository": repo_name,
                "file_path": file_path,
                "url": html_url
            })
            
        return json.dumps({
            "query": query,
            "total_count": data.get("total_count", 0),
            "results": results
        }, indent=2)
        
    except Exception as e:
        return json.dumps({"error": f"GitHub code search failed: {str(e)}"})

