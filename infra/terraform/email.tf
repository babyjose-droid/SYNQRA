# Transactional email via SES (invites, notifications). New SES accounts start in the sandbox:
# request production access in the console before sending to unverified recipients.
resource "aws_sesv2_email_identity" "main" {
  email_identity = var.email_domain
}

resource "aws_route53_record" "ses_dkim" {
  count   = var.route53_zone_id == "" ? 0 : 3
  zone_id = var.route53_zone_id
  name    = "${aws_sesv2_email_identity.main.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.email_domain}"
  type    = "CNAME"
  ttl     = 600
  records = ["${aws_sesv2_email_identity.main.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}
