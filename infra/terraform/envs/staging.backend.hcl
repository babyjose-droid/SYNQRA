# Create once: an S3 bucket (versioned, encrypted) for Terraform state.
bucket       = "REPLACE-synqra-terraform-state"
key          = "synqra/staging.tfstate"
region       = "ap-south-1"
encrypt      = true
use_lockfile = true
