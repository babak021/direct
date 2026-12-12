"""Secrets never reach logs or stored error texts. No Django imports: loaded while logging is configured."""
import logging
import re

_SECRET_RE = re.compile(r"(\bbot)?\d{6,12}:[A-Za-z0-9_-]{30,}"                       # telegram bot token (also inside api.telegram.org/bot<token>/)
                        r"|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{8,}"
                        r"|\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"
                        r"|\bDPK1-[A-Za-z0-9_-]{20,}"
                        r"|(?i:(?:token|secret|password|api[_-]?key|authorization)[\"']?\s*[:=]\s*[\"']?(?:(?i:bearer|basic)\s+)?)[^\s\"'&,;]{6,}"
                        r"|([?&]t=)[0-9a-f]{32}")


def redact(s):
    return _SECRET_RE.sub(lambda m: (m.group(1) or m.group(2) or "") + "***", str(s or ""))


class RedactFilter(logging.Filter):
    def filter(self, record):
        record.msg, record.args = redact(record.getMessage()), ()
        return True


