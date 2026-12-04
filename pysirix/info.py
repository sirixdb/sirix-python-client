from enum import Enum


class NodeType(Enum):
    """
    The node kinds the SirixDB JSON serializer emits in ``metadata.type``.

    The ``OBJECT_NAMED_*`` kinds are *fused* object members: the key and its value
    are stored as a single node, so there is no separate ``OBJECT_KEY`` node and no
    separate value node for them. ``OBJECT_KEY`` and the ``OBJECT_*_VALUE`` kinds
    still occur for members the server did not fuse.
    """

    OBJECT = "OBJECT"
    ARRAY = "ARRAY"
    OBJECT_KEY = "OBJECT_KEY"
    OBJECT_STRING_VALUE = "OBJECT_STRING_VALUE"
    STRING_VALUE = "STRING_VALUE"
    OBJECT_NUMBER_VALUE = "OBJECT_NUMBER_VALUE"
    NUMBER_VALUE = "NUMBER_VALUE"
    OBJECT_BOOLEAN_VALUE = "OBJECT_BOOLEAN_VALUE"
    BOOLEAN_VALUE = "BOOLEAN_VALUE"
    OBJECT_NULL_VALUE = "OBJECT_NULL_VALUE"
    NULL_VALUE = "NULL_VALUE"
    OBJECT_NAMED_OBJECT = "OBJECT_NAMED_OBJECT"
    OBJECT_NAMED_ARRAY = "OBJECT_NAMED_ARRAY"
    OBJECT_NAMED_STRING = "OBJECT_NAMED_STRING"
    OBJECT_NAMED_NUMBER = "OBJECT_NAMED_NUMBER"
    OBJECT_NAMED_BOOLEAN = "OBJECT_NAMED_BOOLEAN"
    OBJECT_NAMED_NULL = "OBJECT_NAMED_NULL"


class InsertPosition(Enum):
    asFirstChild = "asFirstChild"
    asLeftSibling = "asLeftSibling"
    asRightSibling = "asRightSibling"
    replace = "replace"


class DataType(Enum):
    string = "string"
    number = "number"
    boolean = "boolean"
    null = "null"
    jsonFragment = "jsonFragment"


class PlanStage(Enum):
    """
    The query-plan stages ``planStage`` accepts (EXPERIMENTAL, server-side).
    """

    parsed = "parsed"
    optimized = "optimized"
    both = "both"
    candidates = "candidates"
