{{- /* fundament.identity.step_ca: the certificate of a person's enrolment. `fundament-ca-sign`
       puts the person in the token's subject and the identities the model named for them in
       the token's `user` claim (where `step ca token --set-file` puts its data, signed with the
       rest of the token), under `names`; the certificate carries exactly those, as e-mail form
       names, and client usage only. A token without a name renders no certificate: `fail` makes
       step-ca refuse it. The signer decides nothing of whom a segment admits: the
       controller asked that before it called. */ -}}
{{- $sans := list }}
{{- range .Token.user.names }}
{{- $sans = append $sans (dict "type" "email" "value" .) }}
{{- end }}
{{- if not $sans }}{{ fail "the token names no identity" }}{{ end }}
{
  "subject": {"commonName": {{ toJson .Token.sub }}},
  "sans": {{ toJson $sans }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
