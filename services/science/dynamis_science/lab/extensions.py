"""Statistical methods added beside the original set. Each module lists its request types, functions and titles; every interface reads them here."""
from . import general, inference, learned, multimodal, planning

REQUESTS = general.REQUESTS | inference.REQUESTS | multimodal.REQUESTS | learned.REQUESTS | planning.REQUESTS
METHODS = {**general.METHODS, **inference.METHODS, **multimodal.METHODS, **learned.METHODS, **planning.METHODS}
TITLES = {**general.TITLES, **inference.TITLES, **multimodal.TITLES, **learned.TITLES, **planning.TITLES}
