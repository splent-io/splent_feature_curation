from flask_wtf import FlaskForm
from wtforms import SubmitField


class SplentFeatureCurationForm(FlaskForm):
    submit = SubmitField("Save splent_feature_curation")
