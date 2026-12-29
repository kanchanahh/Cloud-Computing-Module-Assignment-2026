# AWS Lambda function: turns a list of entries into a CSV report
import csv
import io


def lambda_handler(event, context):
    entries = event["entries"]
    text = io.StringIO()
    writer = csv.writer(text)

    writer.writerow(["Savings Journal report"])
    writer.writerow(["From", event["start"], "To", event["end"]])
    writer.writerow([])
    writer.writerow(["date", "type", "description", "category", "amount"])

    for item in entries:
        row = [item[k] for k in ("date", "type", "title", "category", "amount")]

        # A leading apostrophe stops Excel running a cell as a formula
        writer.writerow([
            "'" + v if isinstance(v, str)
            and v.startswith(("=", "+", "-", "@"))
            else v
            for v in row
        ])

    spent = sum(i["amount"] for i in entries if i["type"] == "expense")
    saved = sum(i["amount"] for i in entries if i["type"] == "saving")

    writer.writerow([])
    writer.writerow(["Total spent", round(spent, 2)])
    writer.writerow(["Total saved", round(saved, 2)])

    print(f"Report built with {len(entries)} entries")   # goes to CloudWatch
    return {"csv": text.getvalue()}
