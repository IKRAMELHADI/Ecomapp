"""Common security and probe descriptions for live APIs and published contracts."""


def describe(document, service):
    document.setdefault("components", {})["securitySchemes"] = {"gatewayJWT": {
        "type":"http","scheme":"bearer","bearerFormat":"JWT"}}
    document["security"] = [{"gatewayJWT":[]}]
    for path, methods in document["paths"].items():
        if not path.startswith("/v1/"):
            continue
        for method, operation in methods.items():
            operation.setdefault("x-required-scope", service + (":read" if method=="get" else ":write"))
            operation["responses"].update({"401":{"description":"JWT absent ou invalide"},
                                           "403":{"description":"Permission insuffisante"}})
    for endpoint in ("health","ready","metrics"):
        responses={"200":{"description":{"health":"Processus actif", "ready":"PostgreSQL et cle JWT disponibles",
            "metrics":"Exposition Prometheus"}[endpoint]}}
        if endpoint=="ready":
            responses["503"]={"description":"Service indisponible"}
        document["paths"]["/"+endpoint]={"get":{"security":[],"responses":responses}}
    return document
