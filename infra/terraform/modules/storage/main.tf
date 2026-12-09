# PANIC storage: the data bucket (raw logs, features, scores, models, monitoring) and the DynamoDB audit log.
# Both hold data that cannot be rebuilt, so Terraform refuses to destroy them (prevent_destroy).

variable "bucket_name" {
  type = string
}

variable "audit_table_name" {
  type    = string
  default = "panic-audit"
}

variable "noncurrent_version_days" {
  type        = number
  default     = 30
  description = "Overwritten or deleted objects stay recoverable this many days (versioning), then expire."
}

resource "aws_s3_bucket" "data" {
  bucket = var.bucket_name

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "data" {
  bucket = aws_s3_bucket.data.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Lab 2: lifecycle rules. Old object versions and abandoned uploads are the only things that grow without bound.
resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = aws_s3_bucket.data.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = var.noncurrent_version_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.data]
}

# Every alert and decision: who, what, when. Queried by part (dedup) and by status (pending approvals).
resource "aws_dynamodb_table" "audit" {
  name         = var.audit_table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "entity_id"
  range_key    = "event_time"

  attribute {
    name = "entity_id"
    type = "S"
  }
  attribute {
    name = "event_time"
    type = "S"
  }
  attribute {
    name = "status"
    type = "S"
  }

  global_secondary_index {
    name            = "status-index"
    projection_type = "ALL"
    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "event_time"
      key_type       = "RANGE"
    }
  }

  point_in_time_recovery {
    enabled = true # the audit log is the governance record: keep 35 days of point-in-time restore
  }

  lifecycle {
    prevent_destroy = true
    # The index was created by hand (infra/07). Never let a provider-side difference in how it is described
    # rebuild it; change it deliberately if it ever needs to change.
    ignore_changes = [global_secondary_index]
  }
}

output "bucket" {
  value = aws_s3_bucket.data.bucket
}

output "bucket_arn" {
  value = aws_s3_bucket.data.arn
}

output "audit_table" {
  value = aws_dynamodb_table.audit.name
}
