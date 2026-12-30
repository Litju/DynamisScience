"""Statistical methods added beside the original set. Each module lists its request types, functions and titles; every interface reads them here."""
from . import general, inference, multimodal

REQUESTS = general.REQUESTS | inference.REQUESTS | multimodal.REQUESTS
METHODS = {**general.METHODS, **inference.METHODS, **multimodal.METHODS}
TITLES = {**general.TITLES, **inference.TITLES, **multimodal.TITLES}
