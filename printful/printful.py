import requests

from django.conf import settings


class PrintfulAPIClient:
    BASE_API_URL = "https://api.printful.com/"

    def __init__(self, token: str = ""):
        """
        Initialize the GitHubAPIClient.

        :param token: str, The secret token for api access. Pulls from settings by default.
        """
        self.token = token or settings.PRINTFUL_API_TOKEN

    def _make_request(
        self, method: str, endpoint: str, query_params: list = [], data: dict = {}
    ):
        url = f"{self.BASE_API_URL}/{endpoint}"
        l_method = method.lower()
        response = None
        headers = {"Authorization": f"Bearer {self.token}"}
        if l_method not in ["post", "get"]:
            raise ValueError(f"Invalid request method: {method}")
        elif l_method == "post":
            response = requests.post(url, data=data, headers=headers)
        elif l_method == "get":
            response = requests.get(url, params=query_params, headers=headers)
        if response.status_code >= 400:
            raise ValueError(f"Incorrect request: {response.json().get("error")}")

        return response

    def create_order(self):
        pass

    def get_product(self, product_id):
        return self._make_request(method="get", endpoint=f"products/{product_id}")

    def get_products(self):
        return self._make_request(method="get", endpoint="products")
