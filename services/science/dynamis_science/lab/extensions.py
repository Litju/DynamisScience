"""Statistical methods added beside the original set. Each module lists its request types, functions and titles; every interface reads them here."""
from . import estimation, general, inference, learned, multimodal, planning, sport

REQUESTS = general.REQUESTS | inference.REQUESTS | multimodal.REQUESTS | learned.REQUESTS | planning.REQUESTS | sport.REQUESTS | estimation.REQUESTS
METHODS = {**general.METHODS, **inference.METHODS, **multimodal.METHODS, **learned.METHODS, **planning.METHODS, **sport.METHODS, **estimation.METHODS}
TITLES = {**general.TITLES, **inference.TITLES, **multimodal.TITLES, **learned.TITLES, **planning.TITLES, **sport.TITLES, **estimation.TITLES}
