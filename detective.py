import sys
import argparse
import json
from typing import List, Dict, Any, Optional
from rich.console import Console
from rich.markdown import Markdown
from rich.status import Status
from rich.panel import Panel
from rich.table import Table

# Avoid Unicode encoding crashes on Windows console when printing emojis/markdown
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except (AttributeError, IOError):
    pass

import config
import telemetry
from agent import run_agent, run_comparison_agent
from tools import registry_lookup

console = Console()

class TelemetryTracker:
    @property
    def packages(self):
        return telemetry.PACKAGES
        
    @property
    def repos(self):
        return telemetry.REPOS
        
    @property
    def pkg_to_repo(self):
        return telemetry.PKG_TO_REPO

    def track(self, name: str, args: dict, result: str):
        # Tools record directly to telemetry, but fallback just in case
        if result:
            telemetry.track_tool_output(name, args, result)

    def render_tables(self, console):
        if not self.packages:
            return
            
        # 1. Single package
        if len(self.packages) == 1:
            pkg = list(self.packages.keys())[0]
            pkg_data = self.packages[pkg]
            repo_name = self.pkg_to_repo.get(pkg)
            repo_data = self.repos.get(repo_name) if repo_name else None
            
            table = Table(title=f"📊 Telemetry: {pkg}", border_style="cyan", show_header=True)
            table.add_column("Metric", style="bold white")
            table.add_column("Value", style="cyan")
            
            table.add_row("Package Name", f"{pkg} ({pkg_data.get('ecosystem', 'Unknown')})")
            table.add_row("Latest Version", str(pkg_data.get("version", "Unknown")))
            table.add_row("License", str(pkg_data.get("license", "Unknown")))
            
            downloads = pkg_data.get("downloads")
            if isinstance(downloads, int):
                downloads = f"{downloads:,}"
            table.add_row("Downloads (Last Month)", str(downloads))
            table.add_row("Direct Dependencies", str(pkg_data.get("deps", "Unknown")))
            
            vulns = pkg_data.get("vulns")
            if vulns is not None:
                vuln_str = f"[bold red]{vulns}[/bold red]" if vulns > 0 else "[bold green]0[/bold green]"
                highest = pkg_data.get("highest_severity", "NONE")
                if vulns > 0 and highest != "NONE":
                    vuln_str += f" (Highest: [bold red]{highest}[/bold red])"
                table.add_row("Vulnerabilities (OSV)", vuln_str)
                
            if repo_data:
                table.add_row("GitHub Stars", f"{repo_data.get('stars', 0):,}")
                table.add_row("GitHub Forks", f"{repo_data.get('forks', 0):,}")
                table.add_row("Open Issues Count", str(repo_data.get("issues", 0)))
                table.add_row("Commits (Last 90 Days)", str(repo_data.get("commits_90d", 0)))
                
                oldest_days = repo_data.get("oldest_issue_days")
                if oldest_days is not None:
                    oldest_str = f"{oldest_days} days old"
                    if oldest_days > 365:
                        oldest_str = f"[yellow]{oldest_str} (>1 year)[/yellow]"
                    table.add_row("Oldest Open Issue", oldest_str)
                    
                last_commit = repo_data.get("last_commit")
                if last_commit:
                    last_c = last_commit[:10] if len(last_commit) >= 10 else last_commit
                    table.add_row("Last Commit Date", last_c)
                    
                if repo_data.get("is_archived"):
                    table.add_row("Archived Status", "[bold red]ARCHIVED (ReadOnly)[/bold red]")
                    
            console.print(table)
            
        else:
            # 2. Comparison mode
            table = Table(title="📊 Comparative Package Telemetry", border_style="cyan", show_header=True)
            table.add_column("Metric", style="bold white")
            
            pkgs = list(self.packages.keys())
            for p in pkgs:
                table.add_column(f"{p} ({self.packages[p].get('ecosystem', 'npm')})", style="cyan")
                
            # Version
            row = ["Latest Version"]
            for p in pkgs:
                row.append(str(self.packages[p].get("version", "Unknown")))
            table.add_row(*row)
            
            # License
            row = ["License"]
            for p in pkgs:
                row.append(str(self.packages[p].get("license", "Unknown")))
            table.add_row(*row)
            
            # Downloads
            row = ["Downloads (Last Month)"]
            for p in pkgs:
                d = self.packages[p].get("downloads")
                if isinstance(d, int):
                    d = f"{d:,}"
                row.append(str(d))
            table.add_row(*row)
            
            # Dependencies
            row = ["Direct Dependencies"]
            for p in pkgs:
                row.append(str(self.packages[p].get("deps", "Unknown")))
            table.add_row(*row)
            
            # Vulns
            row = ["Vulnerabilities (OSV)"]
            for p in pkgs:
                v = self.packages[p].get("vulns")
                if v is not None:
                    v_str = f"[bold red]{v}[/bold red]" if v > 0 else "[bold green]0[/bold green]"
                    high = self.packages[p].get("highest_severity", "NONE")
                    if v > 0 and high != "NONE":
                        v_str += f" ({high})"
                    row.append(v_str)
                else:
                    row.append("Unknown")
            table.add_row(*row)
            
            # GitHub stats (if available)
            has_any_github = any(self.pkg_to_repo.get(p) in self.repos for p in pkgs)
            if has_any_github:
                # Stars
                row = ["GitHub Stars"]
                for p in pkgs:
                    repo_name = self.pkg_to_repo.get(p)
                    r_data = self.repos.get(repo_name) if repo_name else None
                    if r_data:
                        row.append(f"{r_data.get('stars', 0):,}")
                    else:
                        row.append("N/A")
                table.add_row(*row)
                
                # Open Issues
                row = ["Open Issues Count"]
                for p in pkgs:
                    repo_name = self.pkg_to_repo.get(p)
                    r_data = self.repos.get(repo_name) if repo_name else None
                    if r_data:
                        row.append(str(r_data.get("issues", 0)))
                    else:
                        row.append("N/A")
                table.add_row(*row)
                
                # Recent Commits
                row = ["Commits (90 Days)"]
                for p in pkgs:
                    repo_name = self.pkg_to_repo.get(p)
                    r_data = self.repos.get(repo_name) if repo_name else None
                    if r_data:
                        row.append(str(r_data.get("commits_90d", 0)))
                    else:
                        row.append("N/A")
                table.add_row(*row)
                
                # Last Commit
                row = ["Last Commit Date"]
                for p in pkgs:
                    repo_name = self.pkg_to_repo.get(p)
                    r_data = self.repos.get(repo_name) if repo_name else None
                    if r_data and r_data.get("last_commit"):
                        lc = r_data["last_commit"]
                        row.append(lc[:10] if len(lc) >= 10 else lc)
                    else:
                        row.append("N/A")
                table.add_row(*row)
                
            console.print(table)


def print_banner():
    banner = """
[bold cyan]🕵️  Dependency Detective[/bold cyan]
[dim]Dynamic tool-calling agent to help you decide whether to trust a dependency.[/dim]
"""
    console.print(banner)


def make_logger(tracker: TelemetryTracker):
    """Factory to create a logger that captures execution telemetry."""
    def log_tool_call(name: str, args: dict, stage: str = "start", result: str = None):
        if stage == "start":
            if name == "registry_lookup":
                eco = args.get("ecosystem", "unknown")
                pkg = args.get("package_name", "unknown")
                console.print(f"  [bold yellow]🔍 Registry Lookup:[/bold yellow] Querying {eco} for '{pkg}'...")
            elif name == "vulnerability_check":
                eco = args.get("ecosystem", "unknown")
                pkg = args.get("package_name", "unknown")
                ver = args.get("version", "unknown")
                console.print(f"  [bold red]🛡️  Vulnerability Check:[/bold red] Searching OSV database for '{pkg}@{ver}'...")
            elif name == "github_activity":
                owner = args.get("owner", "unknown")
                repo = args.get("repo", "unknown")
                console.print(f"  [bold blue]📊 GitHub Activity:[/bold blue] Fetching stats for {owner}/{repo}...")
            elif name == "web_discussion_search":
                q = args.get("query", "")
                console.print(f"  [bold magenta]🌐 Web Discussion Search:[/bold magenta] Querying: [italic]\"{q}\"[/italic]...")
            elif name == "github_code_search":
                q = args.get("query", "")
                console.print(f"  [bold green]💻 GitHub Code Search:[/bold green] Searching examples for: [italic]\"{q}\"[/italic]...")
            else:
                console.print(f"  [bold white]🛠️  Tool Call:[/bold white] {name}({args})")
        elif stage == "complete" and result:
            tracker.track(name, args, result)
            
    return log_tool_call


def detect_ecosystem(package_name: str) -> str:
    """Detect if a package is npm or PyPI by checking the registry. Defaults to npm if not found."""
    try:
        res = registry_lookup("npm", package_name)
        data = json.loads(res)
        if "error" not in data:
            return "npm"
    except Exception:
        pass
        
    try:
        res = registry_lookup("pypi", package_name)
        data = json.loads(res)
        if "error" not in data:
            return "pypi"
    except Exception:
        pass
        
    return "npm"


def determine_verdict_style(report_text: str) -> str:
    """Extract the verdict from the report text and return a matching rich border color style."""
    text_lines = report_text.splitlines()
    
    # 1. First look for lines containing 'verdict'
    for line in text_lines:
        line_lower = line.lower()
        if "verdict" in line_lower:
            if "avoid" in line_lower:
                return "bold red"
            if "risky" in line_lower:
                return "red"
            if "caveat" in line_lower or "fine" in line_lower:
                return "yellow"
            if "safe" in line_lower or "default" in line_lower:
                return "green"
                
    # 2. Broad text search fallback
    text_lower = report_text.lower()
    if "avoid" in text_lower:
        return "bold red"
    if "risky" in text_lower:
        return "red"
    if "caveat" in text_lower:
        return "yellow"
    if "safe" in text_lower:
        return "green"
        
    return "cyan"


def handle_execution_error(e: Exception):
    """User-friendly printout for LLM API connection and quota errors."""
    err_msg = str(e)
    if "RESOURCE_EXHAUSTED" in err_msg or "429" in err_msg:
        console.print("\n[bold yellow]⚠️  API Quota Exceeded (429 Resource Exhausted):[/bold yellow]")
        console.print("You have exceeded your LLM provider's rate limits or free tier request quota.")
        console.print("Please wait a minute or configure a paid API key/tier before retrying.")
        console.print(f"[dim]Raw Error Message: {err_msg}[/dim]")
    else:
        console.print(f"\n[bold red]Error executing agent:[/bold red] {err_msg}")


def main():
    print_banner()
    
    parser = argparse.ArgumentParser(description="Dependency Detective - Synthesized Package Verdicts")
    parser.add_argument("packages", nargs="+", help="Package name(s) to investigate. If two are provided, comparisons will be run.")
    parser.add_argument("-e", "--ecosystem", choices=["npm", "pypi"], help="Ecosystem of the package(s). If omitted, autodetect.")
    parser.add_argument("-p", "--provider", choices=["gemini", "anthropic", "openai", "mock"], help="Override default LLM provider.")
    
    args = parser.parse_args()
    
    provider = args.provider or config.get_default_provider()
    
    if provider != "mock":
        available = config.get_available_providers()
        if not available:
            console.print(
                "[bold red]Error:[/bold red] No LLM provider API key found. "
                "Please create a [bold].env[/bold] file and specify at least one of [bold]GEMINI_API_KEY[/bold], "
                "[bold]ANTHROPIC_API_KEY[/bold], or [bold]OPENAI_API_KEY[/bold].\n"
                "See [bold].env.example[/bold] for details."
            )
            sys.exit(1)
    packages = args.packages
    ecosystem = args.ecosystem
    
    tracker = TelemetryTracker()
    logger = make_logger(tracker)
    
    if len(packages) == 1:
        package = packages[0]
        if not ecosystem:
            with console.status(f"[bold green]Detecting ecosystem for '{package}'...", spinner="dots"):
                ecosystem = detect_ecosystem(package)
                console.print(f"🎯 Autodetected ecosystem: [bold cyan]{ecosystem}[/bold cyan]\n")
        
        console.print(f"🕵️  [bold green]Investigating package '{package}' in '{ecosystem}' using '{provider}'...[/bold green]\n")
        
        try:
            with console.status("[bold green]Agent reasoning & running tools...", spinner="dots"):
                report = run_agent(
                    ecosystem=ecosystem,
                    package_name=package,
                    provider=provider,
                    console_logger=logger
                )
            
            # Print telemetry summary card
            tracker.render_tables(console)
            
            # Dynamically style border color based on the verdict recommendation
            verdict_color = determine_verdict_style(report)
            
            console.print("\n" + "─" * 60 + "\n")
            console.print(Panel(Markdown(report), title=f"🕵️ Verdict: {package} ({ecosystem})", border_style=verdict_color))
            
        except Exception as e:
            handle_execution_error(e)
            sys.exit(1)
            
    elif len(packages) == 2:
        pkg1, pkg2 = packages[0], packages[1]
        
        if not ecosystem:
            with console.status(f"[bold green]Detecting ecosystem for '{pkg1}'...", spinner="dots"):
                ecosystem = detect_ecosystem(pkg1)
                console.print(f"🎯 Autodetected ecosystem: [bold cyan]{ecosystem}[/bold cyan]\n")
                
        console.print(f"🕵️  [bold green]Comparing '{pkg1}' vs '{pkg2}' in '{ecosystem}' using '{provider}'...[/bold green]\n")
        
        try:
            with console.status("[bold green]Agent reasoning & running tools...", spinner="dots"):
                report = run_comparison_agent(
                    ecosystem=ecosystem,
                    package_name_1=pkg1,
                    package_name_2=pkg2,
                    provider=provider,
                    console_logger=logger
                )
                
            # Print comparative telemetry summary
            tracker.render_tables(console)
            
            verdict_color = determine_verdict_style(report)
            
            console.print("\n" + "─" * 60 + "\n")
            console.print(Panel(Markdown(report), title=f"🕵️ Comparison: {pkg1} vs {pkg2} ({ecosystem})", border_style=verdict_color))
            
        except Exception as e:
            handle_execution_error(e)
            sys.exit(1)
    else:
        console.print("[bold red]Error:[/bold red] You can specify at most 2 packages to compare.")
        sys.exit(1)

if __name__ == "__main__":
    main()
