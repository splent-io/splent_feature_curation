from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing


class SplentFeatureCurationBehavior(TaskSet):
    def on_start(self):
        self.index()

    @task
    def index(self):
        # The queue is the reviewers': a visitor is sent to sign in (302).
        with self.client.get(
            "/admin/curation", allow_redirects=False, catch_response=True
        ) as response:
            if response.status_code in (200, 302, 403):
                response.success()
            else:
                response.failure(
                    f"SplentFeatureCuration index returned {response.status_code}"
                )


class SplentFeatureCurationUser(HttpUser):
    tasks = [SplentFeatureCurationBehavior]
    wait_time = between(5, 9)
    host = get_host_for_locust_testing()
