{{- /* fundament.identity.step_ca: the certificate of a person's enrolment. `fundament-ca-sign`
       puts the person in the token's subject and the identities the model named for them in
       its claim `names`; the certificate carries exactly those, as e-mail form names, and client
       usage only. The signer decides nothing of whom a segment admits: the controller asked that
       before it called. */ -}}
{{- $sans := list }}
{{- range .Token.names }}
{{- $sans = append $sans (dict "type" "email" "value" .) }}
{{- end }}
{
  "subject": {"commonName": {{ toJson .Token.sub }}},
  "sans": {{ toJson $sans }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
