locals {
  ingest_fn = "vn-market-ingest"

  schedules = {
    intraday = {
      expression = "rate(3 hours)"
      input      = { datasets = ["fx", "gold"], range = "5d" }
    }
    daily-close = {
      expression = "cron(0 12 * * ? *)" # 12:00 UTC = 19:00 giờ Việt Nam, sau khi HOSE đóng cửa
      input      = { datasets = ["stocks", "gold_world"], range = "5d" }
    }
  }
}

data "archive_file" "ingest" {
  type        = "zip"
  source_dir  = "${path.module}/../build/lambda"
  output_path = "${path.module}/../build/ingest.zip"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ingest" {
  name               = local.ingest_fn
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "ingest_logs" {
  role       = aws_iam_role.ingest.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "ingest_s3" {
  name = "write-bronze-only"
  role = aws_iam_role.ingest.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:PutObject"]
      Resource = "${aws_s3_bucket.lake["bronze"].arn}/*"
    }]
  })
}

resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${local.ingest_fn}"
  retention_in_days = 14
}

resource "aws_lambda_function" "ingest" {
  function_name    = local.ingest_fn
  role             = aws_iam_role.ingest.arn
  runtime          = "python3.12"
  handler          = "ingest.handler"
  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256
  timeout          = 120
  memory_size      = 256

  environment {
    variables = {
      BRONZE_BUCKET = aws_s3_bucket.lake["bronze"].bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.ingest]
}

resource "aws_cloudwatch_event_rule" "ingest" {
  for_each            = local.schedules
  name                = "${local.ingest_fn}-${each.key}"
  schedule_expression = each.value.expression
}

resource "aws_cloudwatch_event_target" "ingest" {
  for_each = local.schedules
  rule     = aws_cloudwatch_event_rule.ingest[each.key].name
  arn      = aws_lambda_function.ingest.arn
  input    = jsonencode(each.value.input)
}

resource "aws_lambda_permission" "events" {
  for_each      = local.schedules
  statement_id  = "AllowEventBridge-${each.key}"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.ingest[each.key].arn
}