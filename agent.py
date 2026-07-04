from typing import Optional, Callable
from llm import get_llm_client

SYSTEM_PROMPT = """You are a senior engineer giving a colleague a quick, honest verdict on whether to
depend on a package. You have gathered data from the package registry, GitHub,
a vulnerability database, and community discussion.

When a query is received:
1. Use the tools to gather necessary details about the package. Always check the registry first to find the latest version and the repository details.
2. Note: The registry_lookup tool automatically performs a vulnerability scan internally and returns it in the "vulnerability_info" field. You do NOT need to call vulnerability_check separately unless you need to scan a version other than the latest version.
3. If a GitHub repository is linked, query the GitHub activity (and code search if relevant) to check maintenance signals.
4. Search the web for community discussions (deprecated status, comparison, migrations).
5. Synthesize these details and write a clear, concise senior engineer report with:

1. VERDICT (one line): Safe default / Fine with caveats / Risky / Avoid
2. WHY (2-4 sentences): the specific signals that drove that verdict — not a
   restatement of every number, just what actually matters
3. WATCH FOR: any specific yellow/red flags (unpatched CVE, maintainer
   unresponsive for 18mo, single point of failure with one maintainer, etc.)
4. ALTERNATIVES: 2-3 named alternatives, each with a one-line reason for
   when you'd pick it instead
5. IF MIGRATING: only if relevant — what actually changes in the API surface

Rules & Constraints:
- You must NEVER guess, assume, or hallucinate package metrics, vulnerabilities, or repository activity. You are REQUIRED to execute the corresponding tools (registry_lookup, vulnerability_check, github_activity) to fetch the actual data. Guessing is considered a critical failure. Note that running registry_lookup successfully populates the vulnerability data for the latest version.
- In comparison mode, you MUST execute the registry_lookup and github_activity tools for BOTH packages.
- Do not just restate the raw numbers. A developer can already see "62/100" — your job is to say what that number MEANS for their decision.
- Be willing to say "this is fine, stop worrying about it" — not every package needs hedging. Confidence is part of the value here.
- If data is missing or a tool call failed, say so plainly rather than guessing.
- Calibrate to context: a build-time devDependency has a different risk profile than something bundled into production user-facing code.
- Write your final response in clean markdown.
"""

def run_agent(
    ecosystem: str, 
    package_name: str, 
    provider: Optional[str] = None, 
    console_logger: Optional[Callable[[str, dict], None]] = None
) -> str:
    """
    Run the Dependency Detective agent for a package.
    """
    client = get_llm_client(SYSTEM_PROMPT, provider)
    
    # We formulate a clean prompt for the agent to start investigation
    user_msg = f"Investigate the package '{package_name}' in the '{ecosystem}' ecosystem. Decide which tools to call to gather data before producing your final verdict."
    
    return client.chat(user_msg, console_logger=console_logger)

def run_comparison_agent(
    ecosystem: str, 
    package_name_1: str, 
    package_name_2: str, 
    provider: Optional[str] = None, 
    console_logger: Optional[Callable[[str, dict], None]] = None
) -> str:
    """
    Run the Dependency Detective agent for comparing two packages.
    """
    client = get_llm_client(SYSTEM_PROMPT, provider)
    
    user_msg = (
        f"Investigate and compare '{package_name_1}' vs '{package_name_2}' in the '{ecosystem}' ecosystem. "
        f"Decide which tools to call to gather data for both packages before producing a side-by-side comparative verdict report. "
        f"In your final report, structure it to cover both packages, showing clear comparisons for the Verdict, Why, Watch For, and Recommendations."
    )
    
    return client.chat(user_msg, console_logger=console_logger)
