{{- /* fundament.identity.step_ca: a person's VPN client certificate at the sign-in. `persons`
       maps a mail the issuer vouches for to the person's login. `segments` lists each segment
       that takes certificates: its identities' `domain` and who it admits, `logins` where the
       model knows (a local site), else `groups`, one of which the token's claim must name.
       The certificate names the mail and one identity per admitting segment; anyone no
       segment admits gets no JSON, so the request is refused. */ -}}
{{- $login := "" }}
{{- if hasKey .persons .Token.email }}{{ $login = get .persons .Token.email }}{{ end }}
{{- $sans := list (dict "type" "email" "value" .Token.email) }}
{{- $admitted := false }}
{{- if $login }}
{{- range $segment := .segments }}
{{- $admits := has $login $segment.logins }}
{{- range $group := $segment.groups }}
{{- if has $group $.Token.groups }}{{ $admits = true }}{{ end }}
{{- end }}
{{- if $admits }}
{{- $sans = append $sans (dict "type" "email" "value" (printf "%s@%s" $login $segment.domain)) }}
{{- $admitted = true }}
{{- end }}
{{- end }}
{{- end }}
{{- if $admitted }}
{
  "subject": {"commonName": {{ toJson $login }}},
  "sans": {{ toJson $sans }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
{{- else }}
not admitted: no vpn segment admits {{ .Token.email }}
{{- end }}
