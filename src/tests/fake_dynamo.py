"""Minimal in-memory DynamoDB table for tests that exercise real key handling."""
from botocore.exceptions import ClientError


class FakeTable:
    """Supports the key-based operations the app uses."""

    def __init__(self, items=()):
        self.items = {(i["PK"], i["SK"]): dict(i) for i in items}
        self.fail_on_put = None  # optional predicate(item) -> bool

    def get_item(self, Key, **_):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": dict(item)} if item else {}

    def put_item(self, Item, ConditionExpression=None):
        if self.fail_on_put and self.fail_on_put(Item):
            raise RuntimeError("simulated write failure")
        key = (Item["PK"], Item["SK"])
        if ConditionExpression == "attribute_not_exists(PK)" and key in self.items:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem"
            )
        self.items[key] = dict(Item)

    def query(self, KeyConditionExpression, ExpressionAttributeValues, **_):
        pk, *prefix = ExpressionAttributeValues.values()
        prefix = prefix[0] if prefix else ""
        return {"Items": [
            dict(item) for (item_pk, sk), item in sorted(self.items.items())
            if item_pk == pk and sk.startswith(prefix)
        ]}


class FakeResource:
    """Stand-in for boto3.resource("dynamodb")."""

    def __init__(self, table):
        self.table = table

    def Table(self, _name):
        return self.table

    def batch_get_item(self, RequestItems):
        return {"Responses": {
            name: [
                dict(self.table.items[(k["PK"], k["SK"])])
                for k in request["Keys"] if (k["PK"], k["SK"]) in self.table.items
            ]
            for name, request in RequestItems.items()
        }}
