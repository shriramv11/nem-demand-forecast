"""`forecast` command-line interface.

  forecast ingest  [--days-back 35]                      pull recent data from every source
  forecast build                                         rebuild the clean layer
  forecast train   [--model correction] [--through D]    fit a final model and save it
  forecast predict --date D [--model correction]         forecast the 48 half hours of day D
"""
import argparse
from datetime import date

from src import pipeline
from src.config import FINAL_MODELS


def main(argv=None):
    parser = argparse.ArgumentParser(prog="forecast",
                                     description="Day-ahead electricity demand forecasting for Victoria (NEM)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", help="pull recent data from every source")
    p.add_argument("--days-back", type=int, default=35)

    sub.add_parser("build", help="rebuild the clean layer")

    p = sub.add_parser("train", help="fit a final model and save it to models/")
    p.add_argument("--model", default="correction", choices=list(FINAL_MODELS))
    p.add_argument("--through", type=date.fromisoformat, help="last training day, YYYY-MM-DD")

    p = sub.add_parser("predict", help="forecast the 48 half hours of one day")
    p.add_argument("--date", type=date.fromisoformat, required=True, help="target day, YYYY-MM-DD")
    p.add_argument("--model", default="correction", choices=list(FINAL_MODELS))

    args = parser.parse_args(argv)
    if args.command == "ingest":
        pipeline.ingest(args.days_back)
    elif args.command == "build":
        pipeline.build()
    elif args.command == "train":
        pipeline.train(args.model, args.through)
    elif args.command == "predict":
        pipeline.predict(args.date, args.model)


if __name__ == "__main__":
    main()