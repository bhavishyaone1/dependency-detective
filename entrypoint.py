import os
import sys
import json
import requests

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

# 1. Map GitHub Action inputs to standard environment variables BEFORE importing config or agent
def configure_environment():
    # Helper to resolve keys from action input prefix (INPUT_) or standard env name
    gemini_key = os.getenv("INPUT_GEMINI-API-KEY") or os.getenv("GEMINI_API_KEY")
    openai_key = os.getenv("INPUT_OPENAI-API-KEY") or os.getenv("OPENAI_API_KEY")
    anthropic_key = os.getenv("INPUT_ANTHROPIC-API-KEY") or os.getenv("ANTHROPIC_API_KEY")
    github_token = os.getenv("INPUT_GITHUB-TOKEN") or os.getenv("GITHUB_TOKEN")
    
    if gemini_key:
        os.environ["GEMINI_API_KEY"] = gemini_key
    if openai_key:
        os.environ["OPENAI_API_KEY"] = openai_key
    if anthropic_key:
        os.environ["ANTHROPIC_API_KEY"] = anthropic_key
    if github_token:
        os.environ["GITHUB_TOKEN"] = github_token
        
    provider = os.getenv("INPUT_LLM-PROVIDER") or os.getenv("LLM_PROVIDER")
    if provider:
        os.environ["LLM_PROVIDER"] = provider.lower()
        
    fail_on_risk = os.getenv("INPUT_FAIL-ON-RISK") or os.getenv("FAIL_ON_RISK")
    if fail_on_risk:
        os.environ["INPUT_FAIL-ON-RISK"] = fail_on_risk
        
    tavily_key = os.getenv("INPUT_TAVILY-API-KEY") or os.getenv("TAVILY_API_KEY")
    if tavily_key:
        os.environ["TAVILY_API_KEY"] = tavily_key

configure_environment()

# Now it is safe to import local project modules
from diff_parser import get_new_dependencies
from comment_formatter import format_pr_comment
from agent import run_agent

def action_logger(name: str, args: dict, stage: str = "start", result: str = None):
    """Log tool executions in the Action runner stdout logs."""
    if stage == "start":
        if name == "registry_lookup":
            eco = args.get("ecosystem", "unknown")
            pkg = args.get("package_name", "unknown")
            print(f"  🔍 Tool Call: registry_lookup('{eco}', '{pkg}')")
        elif name == "vulnerability_check":
            eco = args.get("ecosystem", "unknown")
            pkg = args.get("package_name", "unknown")
            ver = args.get("version", "unknown")
            print(f"  🛡️  Tool Call: vulnerability_check('{eco}', '{pkg}', '{ver}')")
        elif name == "github_activity":
            owner = args.get("owner", "unknown")
            repo = args.get("repo", "unknown")
            print(f"  📊 Tool Call: github_activity('{owner}', '{repo}')")
        elif name == "web_discussion_search":
            q = args.get("query", "")
            print(f"  🌐 Tool Call: web_discussion_search('{q}')")
        elif name == "github_code_search":
            q = args.get("query", "")
            print(f"  💻 Tool Call: github_code_search('{q}')")
        else:
            print(f"  🛠️  Tool Call: {name}({args})")

def get_pr_comments(owner: str, repo: str, pr_num: int, token: str) -> list:
    url = f"https://api.github.com/repos/{owner}/{repo}/issues/{pr_num}/comments"
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"
    r = requests.get(url, headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()

def post_pr_comment(owner: str, repo: str, pr_num: int, body: str, token: str):
    url = f"https://api.github.com/repos/{owner}/{repo}/issues/{pr_num}/comments"
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"
    data = {"body": body}
    r = requests.post(url, headers=headers, json=data, timeout=15)
    r.raise_for_status()

def update_pr_comment(owner: str, repo: str, comment_id: int, body: str, token: str):
    url = f"https://api.github.com/repos/{owner}/{repo}/issues/comments/{comment_id}"
    headers = {"Accept": "application/vnd.github.v3+json"}
    if token:
        headers["Authorization"] = f"token {token}"
    data = {"body": body}
    r = requests.patch(url, headers=headers, json=data, timeout=15)
    r.raise_for_status()

def main():
    print("🕵️ Starting Dependency Detective GitHub Action...")
    
    # Extract repository and PR info from GitHub Actions environment
    repo_full = os.getenv("GITHUB_REPOSITORY")
    event_path = os.getenv("GITHUB_EVENT_PATH")
    github_token = os.getenv("GITHUB_TOKEN")
    
    pr_num = None
    owner = None
    repo = None
    
    if repo_full:
        owner, repo = repo_full.split("/", 1)
        
    if event_path and os.path.exists(event_path):
        try:
            with open(event_path, "r") as f:
                event_data = json.load(f)
            if "pull_request" in event_data:
                pr_num = event_data["pull_request"]["number"]
                print(f"🎯 Detected Pull Request: #{pr_num} in {repo_full}")
        except Exception as e:
            print(f"Error parsing event file: {e}")
            
    # Fallback to manual local testing envs if running outside of Actions
    if not pr_num:
        pr_num_str = os.getenv("PR_NUMBER")
        if pr_num_str:
            pr_num = int(pr_num_str)
        owner = os.getenv("REPO_OWNER") or owner
        repo = os.getenv("REPO_NAME") or repo
        print(f"🔧 Running in local simulation mode for PR: #{pr_num} in {owner}/{repo}")
        
    if not pr_num or not owner or not repo:
        print("❌ Error: Missing pull request context. This Action only runs on pull_request events.")
        sys.exit(1)
        
    if not github_token:
        print("⚠️ Warning: GITHUB_TOKEN is not set. API calls to GitHub may be rate-limited.")
        
    # 2. Fetch newly added dependencies
    print("🔍 Parsing PR diffs to find new dependencies...")
    try:
        new_deps = get_new_dependencies(owner, repo, pr_num, github_token)
    except Exception as e:
        print(f"❌ Error parsing diff: {e}")
        sys.exit(1)
        
    npm_packages = new_deps.get("npm", [])
    pypi_packages = new_deps.get("pypi", [])
    
    total_new = len(npm_packages) + len(pypi_packages)
    print(f"📊 Found {total_new} newly-added dependencies: npm={npm_packages}, PyPI={pypi_packages}")
    
    if total_new == 0:
        print("✅ No new dependencies detected. Exiting cleanly.")
        sys.exit(0)
        
    # 3. Analyze each package via our existing Dependency Detective agent
    provider = os.getenv("LLM_PROVIDER")
    reports = []
    
    # Analyze npm packages
    for pkg in npm_packages:
        print(f"🕵️ Auditing npm package '{pkg}'...")
        try:
            report = run_agent("npm", pkg, provider=provider, console_logger=action_logger)
            print("\n--- Raw Agent Report ---")
            print(report)
            print("------------------------\n")
        except Exception as e:
            print(f"⚠️ Error auditing '{pkg}': {e}")
            report = f"### Error auditing npm package '{pkg}'\nFailed to scan package due to LLM provider or rating error:\n```\n{str(e)}\n```"
        reports.append({"package": pkg, "ecosystem": "npm", "report": report})
        
    # Analyze PyPI packages
    for pkg in pypi_packages:
        print(f"🕵️ Auditing PyPI package '{pkg}'...")
        try:
            report = run_agent("PyPI", pkg, provider=provider, console_logger=action_logger)
            print("\n--- Raw Agent Report ---")
            print(report)
            print("------------------------\n")
        except Exception as e:
            print(f"⚠️ Error auditing '{pkg}': {e}")
            report = f"### Error auditing PyPI package '{pkg}'\nFailed to scan package due to LLM provider or rating error:\n```\n{str(e)}\n```"
        reports.append({"package": pkg, "ecosystem": "pypi", "report": report})
        
    # 4. Generate batched markdown comment
    print("📝 Formatting PR comment...")
    comment_body = format_pr_comment(reports)
    
    # 5. Fail Action check run if fail-on-risk setting is active and high-risk packages exist
    fail_on_risk = os.getenv("INPUT_FAIL-ON-RISK", "false").lower() in ("true", "yes", "1")
    has_risky_pkg = False
    risky_pkgs = []
    
    if fail_on_risk:
        from comment_formatter import parse_verdict_and_why
        for item in reports:
            verdict, _ = parse_verdict_and_why(item["report"])
            v_lower = verdict.lower()
            if "risky" in v_lower or "avoid" in v_lower:
                has_risky_pkg = True
                risky_pkgs.append(f"{item['package']} ({verdict})")

    # If running locally without posting flag, print comment and exit
    if os.getenv("LOCAL_TEST_ONLY") == "true":
        print("\n--- Batched PR Comment (Local Test Only) ---")
        # Ensure utf-8 terminal output support in local test print
        if sys.stdout.encoding != 'utf-8':
            try:
                sys.stdout.reconfigure(encoding='utf-8')
            except Exception:
                pass
        print(comment_body)
        print("--------------------------------------------")
        if has_risky_pkg:
            print(f"\n❌ Security Policy Violation (Local Simulation): High-risk dependencies detected: {', '.join(risky_pkgs)}")
            sys.exit(1)
        sys.exit(0)
        
    # 6. Post or Update PR comment on GitHub
    print("✉️ Posting report comment to Pull Request...")
    try:
        comments = get_pr_comments(owner, repo, pr_num, github_token)
        existing_comment_id = None
        for comment in comments:
            if "<!-- dependency-detective-report -->" in comment.get("body", ""):
                existing_comment_id = comment["id"]
                break
                
        if existing_comment_id:
            print(f"🔄 Found existing detective comment (ID: {existing_comment_id}). Updating it...")
            update_pr_comment(owner, repo, existing_comment_id, comment_body, github_token)
            print("✅ Comment updated successfully!")
        else:
            print("🆕 No existing detective comment found. Creating a new one...")
            post_pr_comment(owner, repo, pr_num, comment_body, github_token)
            print("✅ Comment created successfully!")
            
    except Exception as e:
        print(f"❌ Error communicating with GitHub API: {e}")
        sys.exit(1)
        
    if has_risky_pkg:
        print(f"\n❌ Security Policy Violation: High-risk dependencies detected: {', '.join(risky_pkgs)}")
        print("Failing the Action run as requested by 'fail-on-risk' input setting.")
        sys.exit(1)

if __name__ == "__main__":
    main()
