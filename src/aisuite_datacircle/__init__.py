"""Tools for aisuite on Datacircle's open API (https://api.datacircle.dev/v1): find the best GTM APIs, no key."""

from aisuite_datacircle._api import BASE_URL, DatacircleError
from aisuite_datacircle.tools import (
    FUNCTIONS,
    TOOL_NAMES,
    datacircle_best_plans,
    datacircle_list_apis,
    datacircle_provider,
    datacircle_search_plans,
    datacircle_tools,
    run,
)

__version__ = "0.1.0"
__all__ = ["BASE_URL", "DatacircleError", "FUNCTIONS", "TOOL_NAMES", "datacircle_best_plans", "datacircle_list_apis",
           "datacircle_provider", "datacircle_search_plans", "datacircle_tools", "run"]
