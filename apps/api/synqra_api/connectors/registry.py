from .base import Connector
from .gdrive import GoogleDrive
from .microsoft import Microsoft
from .notion import Notion

CONNECTORS: dict[str, Connector] = {c.provider: c for c in (GoogleDrive(), Microsoft(), Notion())}
