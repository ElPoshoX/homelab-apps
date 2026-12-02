"""Read-only Actions evidence for ElPoshoX bot PRs using the existing PAT.

The output is evidence, not a merge approval; compare it with required workflows,
branch policy, reviews and the current head SHA before merging.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://api.github.com"
ORG = "ElPoshoX"
BOTS = {"dependabot[bot]", "renovate[bot]"}
MAX_PAGES = 20
MAX_STEP_LOG_BYTES = 4 * 1024 * 1024


def token():
    value = os.environ.get("MCP_GITHUB_API_KEY")
    if value:
        return value.strip()
    for line in Path("/opt/data/.env").read_text().splitlines():
        if line.startswith("MCP_GITHUB_API_KEY="):
            value = line.partition("=")[2].strip()
            if value:
                return value
    raise RuntimeError("MCP_GITHUB_API_KEY is unavailable")


def api(path, credential, params=None):
    query = "?" + urllib.parse.urlencode(params) if params else ""
    request = urllib.request.Request(BASE + path + query, headers={
        "Authorization": "Bearer " + credential,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ElPoshoX-Dependency-PR-Preflight/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GitHub API HTTP {error.code} on {path}") from None


def pages(path, credential, key=None, extra=None):
    values = []
    for page in range(1, MAX_PAGES + 1):
        result = api(path, credential, {"per_page": 100, "page": page, **(extra or {})})
        items = result[key] if key else result
        if not isinstance(items, list):
            raise RuntimeError(f"Expected a list at {path}")
        values.extend(items)
        if key and "total_count" in result:
            total = result["total_count"]
            if len(values) >= total:
                if len(values) != total:
                    raise RuntimeError(f"Pagination count mismatch at {path}")
                return values
        elif len(items) < 100:
            return values
        if not items:
            return values
    raise RuntimeError(f"Pagination exceeded {MAX_PAGES} pages at {path}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never forward the GitHub bearer token to signed log URLs."""

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def safe_log_cell(value):
    """Allow identifiers and paths, never arbitrary finding text or matched secrets."""
    value = value.strip()
    if (not re.fullmatch(r"[A-Za-z0-9_./:+@-]{1,120}", value)
            or value.lower().startswith(("ghp_", "github_pat_", "gho_", "sk-"))):
        return None
    return value


def table_findings(text):
    findings = []
    headers = None
    for line in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines():
        if "│" not in line:
            continue
        cells = [cell.strip() for cell in line.split("│")[1:-1]]
        if "Severity" in cells and ("Vulnerability" in cells or "Rule" in cells):
            headers = cells
            continue
        if not headers or len(cells) != len(headers):
            continue
        values = dict(zip(headers, cells))
        if values.get("Severity") not in ("HIGH", "CRITICAL"):
            continue
        if "Vulnerability" in headers:
            package = safe_log_cell(values.get("Library", ""))
            advisory = safe_log_cell(values["Vulnerability"])
            if package and advisory:
                findings.append({"scanner": "vulnerability", "package": package,
                                 "advisory": advisory, "severity": values["Severity"],
                                 "installed": safe_log_cell(values.get("Installed Version", "")),
                                 "fixed": safe_log_cell(values.get("Fixed Version", ""))})
        else:
            path = safe_log_cell(values.get("File", ""))
            rule = safe_log_cell(values.get("Rule", ""))
            if path and rule:
                findings.append({"scanner": "secret", "file": path,
                                 "rule": rule, "severity": values["Severity"]})
        if len(findings) >= 20:
            break
    return findings


def failed_step_diagnostics(root, job_id, step_number, credential):
    path = f"{root}/actions/jobs/{job_id}/steps/{step_number}/logs"
    request = urllib.request.Request(BASE + path, headers={
        "Authorization": "Bearer " + credential,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20):
            return {"available": False, "reason": "Expected GitHub log redirect"}
    except urllib.error.HTTPError as error:
        if error.code != 302:
            return {"available": False, "reason": f"GitHub API HTTP {error.code}"}
        location = error.headers.get("Location", "")
    parsed = urllib.parse.urlsplit(location)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return {"available": False, "reason": "Unsafe log redirect"}
    # The signed URL is fetched without the GitHub Authorization header.
    try:
        with urllib.request.urlopen(urllib.request.Request(location), timeout=30) as response:
            data = response.read(MAX_STEP_LOG_BYTES + 1)
    except (urllib.error.URLError, OSError) as error:
        return {"available": False, "reason": type(error).__name__}
    truncated = len(data) > MAX_STEP_LOG_BYTES
    text = data[:MAX_STEP_LOG_BYTES].decode("utf-8", errors="replace")
    identifiers = sorted(set(re.findall(r"(?:CVE-\d{4}-\d{4,}|GHSA-[a-z0-9-]{14})", text, re.I)))
    totals = re.findall(r"Total:\s*(\d+)\s*\(\s*HIGH:\s*(\d+)\s*,\s*CRITICAL:\s*(\d+)\s*\)", text, re.I)
    lower = text.lower()
    categories = []
    for label, markers in (
        ("vulnerability_findings", ("vulnerability found", "vulnerabilities found", "total:", "cve-")),
        ("authentication_or_permission", ("resource not accessible", "permission denied", "unauthorized", "forbidden")),
        ("registry_or_network", ("connection refused", "rate limit", "failed to download", "timeout")),
        ("scanner_error", ("fatal error", "failed to scan", "unable to initialize")),
    ):
        if any(marker in lower for marker in markers):
            categories.append(label)
    return {"available": True, "log_sha256": hashlib.sha256(data).hexdigest(),
            "bytes_read": len(data), "truncated": truncated, "categories": categories,
            "advisory_ids": identifiers[:50], "advisory_ids_truncated": len(identifiers) > 50,
            "finding_rows": table_findings(text),
            "high_critical_totals": [{"total": int(total), "high": int(high),
                                      "critical": int(critical)} for total, high, critical in totals[:10]]}


def job_evidence(root, job, credential):
    steps = []
    for step in job.get("steps", []):
        item = {"name": step.get("name"), "number": step.get("number"),
                "status": step.get("status"), "conclusion": step.get("conclusion")}
        if step.get("conclusion") == "failure" and step.get("number") is not None:
            item["diagnostics"] = failed_step_diagnostics(root, job["id"], step["number"], credential)
        steps.append(item)
    return {"name": job.get("name"), "status": job.get("status"),
            "conclusion": job.get("conclusion"), "url": job.get("html_url"), "steps": steps}


def evidence(owner, repo, pr, credential):
    root = f"/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}"
    path = root + "/actions/runs"
    sha = pr["head"]["sha"]
    runs = pages(path, credential, "workflow_runs", {"head_sha": sha})
    candidates = [run for run in runs if run.get("head_sha") == sha]
    fallback_total = None
    if not candidates:
        # GitHub may associate pull_request runs with a synthetic merge commit.
        recent = api(path, credential, {"event": "pull_request", "per_page": 100})
        fallback_total = recent.get("total_count", 0)
        for run in recent.get("workflow_runs", []):
            if any(item.get("number") == pr["number"] for item in run.get("pull_requests", [])):
                candidates.append(run)
    output = []
    for run in candidates:
        jobs = pages(f"{root}/actions/runs/{run['id']}/jobs", credential, "jobs")
        output.append({
            "id": run["id"], "url": run.get("html_url"), "event": run.get("event"),
            "head_sha": run.get("head_sha"), "head_branch": run.get("head_branch"),
            "status": run.get("status"), "conclusion": run.get("conclusion"),
            "jobs": [job_evidence(root, job, credential) for job in jobs]})
    return {"repo": f"{owner}/{repo}", "number": pr["number"],
            "url": pr.get("html_url"), "head_sha": sha, "run_count": len(output),
            "fallback_recent_run_count": fallback_total,
            "fallback_incomplete": fallback_total is not None and fallback_total > 100,
            "runs": output}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", help="Only inspect this repository in ElPoshoX")
    parser.add_argument("--pr", type=int, help="Only inspect this PR; requires --repo")
    args = parser.parse_args()
    if args.pr and not args.repo:
        parser.error("--pr requires --repo")
    if args.repo and not re.fullmatch(r"[A-Za-z0-9_.-]+", args.repo):
        parser.error("Invalid repository name")
    credential = token()
    repos = ([{"name": args.repo, "owner": {"login": ORG}}] if args.repo else
             pages(f"/orgs/{ORG}/repos", credential, extra={"type": "all"}))
    output = []
    for repo in repos:
        if repo.get("archived") or repo.get("fork"):
            continue
        owner, name = repo["owner"]["login"], repo["name"]
        pulls = pages(f"/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}/pulls",
                      credential, extra={"state": "open"})
        for pr in pulls:
            if args.pr and pr["number"] != args.pr:
                continue
            if pr.get("user", {}).get("login") in BOTS:
                output.append(evidence(owner, name, pr, credential))
    print(json.dumps({"org": ORG, "bot_pr_count": len(output), "pull_requests": output},
                     sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print(json.dumps({"error": str(error), "ci_verified": False}))
        sys.exit(1)
