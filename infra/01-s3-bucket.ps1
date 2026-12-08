<#
  PANIC step 01: S3 data bucket. Run Dec 1, 2026 (done).
  Kept as a record and so it can be rebuilt. Run from the repo root.
#>
$env:AWS_PROFILE = "panic"
$env:AWS_DEFAULT_REGION = "us-east-1"
$Bucket = "panic-dev-data-278634873542"

# Stop unless this is the PANIC account
$acct = aws sts get-caller-identity --query Account --output text
if ($acct -ne "278634873542") { Write-Host "Wrong account: $acct"; exit 1 }

aws s3api create-bucket --bucket $Bucket
aws s3api put-public-access-block --bucket $Bucket --public-access-block-configuration "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"
aws s3api put-bucket-versioning --bucket $Bucket --versioning-configuration Status=Enabled
aws s3api put-bucket-tagging --bucket $Bucket --tagging "TagSet=[{Key=project,Value=panic},{Key=course,Value=cs401r}]"
aws s3api get-bucket-encryption --bucket $Bucket

# Data: raw/ is never edited; processed/ holds the paper's ready-made tables
aws s3 cp "sources\03-dataset\calchas-data\raw_data\dataset(opensource).csv" "s3://$Bucket/raw/calchas/events.csv"
aws s3 sync "sources\03-dataset\calchas-data\processed_data" "s3://$Bucket/processed/calchas/"
aws s3 ls "s3://$Bucket/" --recursive --human-readable --summarize
