# ---------- Report function (serverless) ----------
# Terraform zips the Python file and uploads it as a Lambda function
data "archive_file" "report" {
  type        = "zip"
  source_file = "${path.module}/report_lambda.py"
  output_path = "${path.module}/report_lambda.zip"
}

resource "aws_lambda_function" "report" {
  function_name    = "savings-journal-report"
  filename         = data.archive_file.report.output_path
  source_code_hash = data.archive_file.report.output_base64sha256
  handler          = "report_lambda.lambda_handler"
  runtime          = "python3.13"
  timeout          = 10

  # Learner Lab does not allow new roles, so use the existing one
  role = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/LabRole"
}
