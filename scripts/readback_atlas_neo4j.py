"""Read the already imported VietMusicGraph subset without modifying Neo4j."""

import argparse
import os
from pathlib import Path

from neo4j import GraphDatabase

from vietmusicgraph.core.io import atomic_json, read_json


def readback(session, scope):
    queries = (
        "MATCH (n:VMGResearchSubset {scope:$scope}) RETURN count(n) AS nodes",
        "MATCH (:VMGResearchSubset {scope:$scope})-[r {scope:$scope}]->(:VMGResearchSubset {scope:$scope}) "
        "RETURN count(r) AS edges, count(DISTINCT type(r)) AS relation_types",
        "MATCH p=(a:VMGResearchSubset {scope:$scope})-[r {scope:$scope}]"
        "-(:VMGResearchSubset {scope:$scope})-[s {scope:$scope}]-(c:VMGResearchSubset {scope:$scope}) "
        "WHERE a<>c RETURN length(p) AS hops LIMIT 1",
    )
    results = {}
    for query in queries:
        results.update(session.execute_read(lambda tx: dict(tx.run(query, scope=scope).single(strict=True))))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uri", default="bolt://127.0.0.1:17687")
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--docker-env", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.docker_env:
        auth = next(
            line.split("=", 1)[1].strip().strip("\"'").split("/", 1)
            for line in args.docker_env.read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("NEO4J_AUTH=")
        )
    else:
        auth = (os.environ["NEO4J_USERNAME"], os.environ["NEO4J_PASSWORD"])
    receipt = read_json(args.receipt)
    with (
        GraphDatabase.driver(args.uri, auth=tuple(auth)) as driver,
        driver.session(database="neo4j") as session,
    ):
        result = readback(session, receipt["scope"])
    if result != {**receipt["readback"], "hops": 2}:
        raise ValueError(f"Readback differs from the published receipt: {result}")
    atomic_json(args.output, {"scope": receipt["scope"], **result})
    print(result)


if __name__ == "__main__":
    main()
