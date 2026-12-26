from airflow.sdk import Connection


def resolve_base_url(connection_id: str) -> str:
    connection = Connection.get(connection_id)

    schema = connection.schema
    host = connection.host
    port = connection.port

    if schema not in ("http", "https"):
        raise ValueError(
            f"Unsupported schema: {schema}"
        )

    if not host:
        raise ValueError(
            f"Missing host: {connection_id}"
        )

    url = f"{schema}://{host}"

    if port is not None:
        url = f"{url}:{port}"

    return url