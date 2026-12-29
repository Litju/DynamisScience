"""Statistical methods added beside the original set. Each module lists its request types, functions and titles; every interface reads them here."""
from . import general, inference

REQUESTS = general.REQUESTS | inference.REQUESTS
METHODS = {**general.METHODS, **inference.METHODS}
TITLES = {**general.TITLES, **inference.TITLES}
