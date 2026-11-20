{{- /* fundament.identity.step_ca: a person's VPN client certificate. The login provisioner's
       templateData `admitted` maps a mail the issuer vouches for to the person's login;
       anyone else gets no JSON, so the request is refused. */ -}}
{{- if hasKey .admitted .Token.email }}
{
  "subject": {"commonName": {{ toJson (get .admitted .Token.email) }}},
  "sans": [{"type": "email", "value": {{ toJson .Token.email }}}],
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
{{- else }}
not admitted: no vpn segment admits {{ .Token.email }}
{{- end }}
