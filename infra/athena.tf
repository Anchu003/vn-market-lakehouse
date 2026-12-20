locals {
  # Cột nào có trong Parquet thì khai báo ở đây. Athena đọc Parquet theo tên cột.
  tables = {
    stg_fx_rates = {
      snapshot_ts      = "timestamp"
      snapshot_date_vn = "date"
      currency_code    = "string"
      currency_name    = "string"
      buy_cash         = "double"
      buy_transfer     = "double"
      sell             = "double"
      ingested_at      = "timestamp"
      source_file      = "string"
    }
    stg_gold_pnj = {
      product_code      = "string"
      product_name      = "string"
      sell_price        = "double"
      buy_price         = "double"
      source_updated_at = "string"
      ingested_at       = "timestamp"
      source_file       = "string"
    }
    stg_gold_world_daily = {
      trade_date  = "date"
      open        = "double"
      high        = "double"
      low         = "double"
      close       = "double"
      volume      = "bigint"
      symbol      = "string"
      currency    = "string"
      ingested_at = "timestamp"
      source_file = "string"
    }
    stg_stock_daily = {
      trade_date  = "date"
      open        = "double"
      high        = "double"
      low         = "double"
      close       = "double"
      volume      = "bigint"
      adj_close   = "double"
      symbol      = "string"
      currency    = "string"
      ingested_at = "timestamp"
      source_file = "string"
    }
  }
}

resource "aws_glue_catalog_database" "vn_market" {
  name = "vn_market"
}

resource "aws_glue_catalog_table" "stg" {
  for_each      = local.tables
  name          = each.key
  database_name = aws_glue_catalog_database.vn_market.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    classification = "parquet"
    EXTERNAL       = "TRUE"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.lake["staging"].bucket}/${each.key}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    dynamic "columns" {
      for_each = each.value
      content {
        name = columns.key
        type = columns.value
      }
    }
  }
}

resource "aws_athena_workgroup" "lakehouse" {
  name = "vn-market"

  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 1073741824 # chặn mỗi truy vấn quét quá 1 GB

    result_configuration {
      output_location = "s3://${aws_s3_bucket.lake["athena-results"].bucket}/results/"
    }
  }
}