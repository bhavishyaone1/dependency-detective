import re

def parse_verdict_and_why(report: str) -> tuple:
    """Parse the Verdict and the Why section from the markdown report."""
    verdict = "Unknown"
    why = "No summary provided."
    
    lines = [line.strip() for line in report.splitlines()]
    
    # 1. Parse Verdict
    for line in lines:
        if line.upper().startswith("VERDICT:"):
            verdict = line.split(":", 1)[1].strip()
            break
        elif line.upper().startswith("1. VERDICT:"):
            verdict = line.split(":", 1)[1].strip()
            break
            
    # 2. Parse Why
    in_why = False
    why_lines = []
    for line in lines:
        upper_line = line.upper()
        if upper_line.startswith("WHY:") or upper_line.startswith("2. WHY:"):
            in_why = True
            content = line.split(":", 1)[1].strip()
            if content:
                why_lines.append(content)
            continue
        elif in_why:
            if (upper_line.startswith("WATCH FOR:") or 
                upper_line.startswith("3. WATCH FOR:") or 
                upper_line.startswith("ALTERNATIVES:") or 
                upper_line.startswith("4. ALTERNATIVES:") or
                upper_line.startswith("---") or
                line.startswith("#")):
                break
            if line:
                why_lines.append(line)
                
    if why_lines:
        why = " ".join(why_lines).strip()
        
    return verdict, why

def get_verdict_emoji(verdict: str) -> str:
    """Map verdict text to a colored indicator emoji."""
    v_lower = verdict.lower()
    if "avoid" in v_lower:
        return "🔴 Avoid"
    elif "risky" in v_lower:
        return "🟠 Risky"
    elif "caveat" in v_lower:
        return "🟡 Fine with caveats"
    elif "safe" in v_lower:
        return "🟢 Safe default"
    return "⚪ Unknown"

def format_pr_comment(reports: list) -> str:
    """
    Format a list of package audit reports into a single, cohesive PR comment.
    Each package will have an entry in a summary table and a collapsible details section.
    """
    if not reports:
        return "<!-- dependency-detective-report -->\n### 🕵️ Dependency Detective\nNo new dependencies detected."
        
    # Calculate overall verdict based on the highest risk package
    overall_verdict = "Safe default"
    highest_severity = 0
    severity_map = {
        "safe default": (1, "🟢 Safe default"),
        "fine with caveats": (2, "🟡 Fine with caveats"),
        "risky": (3, "🟠 Risky"),
        "avoid": (4, "🔴 Avoid"),
        "unknown": (0, "⚪ Unknown")
    }
    
    for item in reports:
        verdict, _ = parse_verdict_and_why(item["report"])
        v_clean = verdict.strip().lower()
        level = 0
        display = "⚪ Unknown"
        for k, (lvl, disp) in severity_map.items():
            if k in v_clean:
                level = lvl
                display = disp
                break
        if level > highest_severity:
            highest_severity = level
            overall_verdict = display
            
    if highest_severity == 0:
        overall_verdict = "⚪ Unknown"
        
    # Determine alert style based on overall severity
    alert_type = "NOTE"
    if highest_severity >= 3:
        alert_type = "WARNING"
    elif highest_severity == 2:
        alert_type = "IMPORTANT"

    comment_lines = []
    comment_lines.append("<!-- dependency-detective-report -->")
    comment_lines.append("## 🕵️ Dependency Detective Report")
    comment_lines.append("")
    comment_lines.append(f"> [!{alert_type}]")
    comment_lines.append(f"> **Overall Verdict**: {overall_verdict}")
    comment_lines.append(f"> Audited **{len(reports)}** newly introduced dependency package{'s' if len(reports) > 1 else ''}.")
    comment_lines.append("")
    comment_lines.append("Here is a summary breakdown of the new packages:")
    comment_lines.append("")
    
    # 1. Generate Summary Table
    comment_lines.append("| Package | Ecosystem | Verdict | Summary |")
    comment_lines.append("| :--- | :--- | :--- | :--- |")
    
    details_sections = []
    
    for item in reports:
        pkg = item["package"]
        eco = item["ecosystem"]
        report_text = item["report"]
        
        verdict, why = parse_verdict_and_why(report_text)
        emoji_verdict = get_verdict_emoji(verdict)
        
        # Add to summary table
        comment_lines.append(f"| **{pkg}** | `{eco}` | {emoji_verdict} | {why} |")
        
        # Add collapsible details section
        details_md = f"""
<details>
<summary>📦 <b>{pkg}</b> ({eco}) - <b>{verdict}</b> (Click to expand)</summary>
<br/>

{report_text}

</details>
"""
        details_sections.append(details_md.strip())
        
    comment_lines.append("")
    comment_lines.append("---")
    comment_lines.append("")
    comment_lines.append("### 🔍 Detailed Reports")
    comment_lines.append("")
    comment_lines.extend(details_sections)
    
    return "\n".join(comment_lines)
