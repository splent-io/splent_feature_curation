from splent_io.splent_feature_curation.models import Curation
from splent_framework.repositories.BaseRepository import BaseRepository


class CurationRepository(BaseRepository):
    def __init__(self):
        super().__init__(Curation)
