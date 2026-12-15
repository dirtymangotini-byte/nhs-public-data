"""NHS England Digital (NHS Digital) statistical publications probe.

digital.nhs.uk answers scripted reads from a datacentre with a Cloudflare
browser challenge. No login or browser workaround is used. The source is
reported as unsourceable, with the reason, in the run report and docs.
"""

from __future__ import annotations

from ..core import Collector
from ..http import FetchError

PUBLICATIONS_URL = "https://digital.nhs.uk/data-and-information/publications/statistical"


def collect(collector: Collector, *, url: str = PUBLICATIONS_URL) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "nhs-digital",
        "status": "unsourceable",
        "url": url,
        "rows": 0,
        "notes": [],
        "error": None,
    }
    try:
        html = collector.fetcher.get_text(url)
        if "just a moment" in html.lower() or "cf-chl" in html.lower():
            report["error"] = "Cloudflare browser challenge (HTML challenge page)"
            report["notes"].append("Cannot be reached unattended without a browser; listed as unsourceable.")
        else:
            report["status"] = "reachable_not_collected"
            report["error"] = "page was reachable, but this collector has no parser for it"
            report["notes"].append("Not collected; NHS England statistics are collected from the statistical work areas index.")
    except FetchError as error:
        message = str(error)
        report["error"] = message
        if "403" in message or "challenge" in message.lower() or "WAF" in message:
            report["notes"].append(
                "Blocked by a browser challenge (Cloudflare/WAF). Cannot be reached unattended; listed as unsourceable."
            )
        else:
            report["notes"].append("Could not be reached unattended during this run.")
    collector.log(f"nhs-digital: {report['status']} ({report['error']})")
    return report
