from splent_io.splent_feature_curation.repositories import CurationRepository
from splent_framework.services.BaseService import BaseService


class CurationService(BaseService):
    def __init__(self):
        super().__init__(CurationRepository())
