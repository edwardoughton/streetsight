"""streetsight: download the street-level images most likely to show a tall structure.

    import streetsight
    result = streetsight.find_view(38.828259, -77.364264, 35)    # lat, lon, height in metres
    result.images                                                # downloaded views, best first
    summary = streetsight.find_views('sites.csv', n_images=3)
"""
from .batch import find_views
from .pipeline import ViewResult, find_view

__version__ = '0.3.0'
__all__ = ['find_view', 'find_views', 'ViewResult']
