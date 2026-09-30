import argparse
import json
from services.related_user_service import RelatedUserService

parser = argparse.ArgumentParser()
parser.add_argument("query")
args = parser.parse_args()

print(
    json.dumps(
        RelatedUserService().search(args.query),
        ensure_ascii=False,
        indent=2,
    )
)
