import requests


class ApiError(Exception):
    pass


class Api:
    def __init__(self, base="http://10.0.2.2:8000"):   # 10.0.2.2 = host PC as seen from the Android emulator
        self.base, self.token, self.user = base, None, {}

    def _call(self, method, path, raw=False, **kw):
        h = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            r = requests.request(method, f"{self.base}/api{path}", headers=h, timeout=20, **kw)
        except requests.RequestException:
            raise ApiError(f"Cannot reach server at {self.base}")
        if r.status_code >= 400:
            try: msg = r.json().get("detail") or str(r.json())
            except ValueError: msg = f"Server error {r.status_code}"
            raise ApiError(msg)
        return r.content if raw else r.json()

    def get(self, path, **params): return self._call("GET", path, params=params)
    def post(self, path, **data): return self._call("POST", path, json=data)
    def patch(self, path, **data): return self._call("PATCH", path, json=data)
    def download(self, path, **params): return self._call("GET", path, raw=True, params=params)

    def login(self, email, password):
        d = self._call("POST", "/auth/login/", json={"email": email, "password": password})
        self.token, self.user = d["access"], d
        return d
