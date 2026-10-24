from flask import render_template
from splent_io.splent_feature_curation import curation_bp


@curation_bp.route("/curation", methods=["GET"])
def index():
    return render_template("curation/index.html")
