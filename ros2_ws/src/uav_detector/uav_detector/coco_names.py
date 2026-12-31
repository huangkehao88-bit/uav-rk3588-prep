"""COCO 80 类名（YOLO 系列输出的 class_id 就是这张表的索引）。

单独一个文件是为了让 `detector_node` 写 jsonl 时能带上可读类名，
同时避免在节点里塞 80 行长字面量。
"""

COCO_NAMES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
]


def name_of(class_id: int) -> str:
    """class_id → 类名；越界时返回 "cls_<id>"，不抛异常（日志不该因为模型换了就崩）。"""
    try:
        return COCO_NAMES[int(class_id)]
    except (IndexError, ValueError, TypeError):
        return f"cls_{class_id}"
