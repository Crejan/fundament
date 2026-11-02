"""A relying party's declared SAML attribute as the engine's protocol mapper.

A party's attribute names are its own, verbatim. The source is a user property the engine
knows (`id`, `firstName`, `lastName`) or else an attribute of the user, a federated one such as
the Kerberos principal included.
"""

PROPERTIES = frozenset({"id", "username", "email", "firstName", "lastName"})


def saml_mapper(attribute):
    """{name, source} as a protocol mapper."""
    name, source = attribute["name"], attribute["source"]
    return {
        "name": name,
        "protocol": "saml",
        "protocolMapper": ("saml-user-property-mapper" if source in PROPERTIES
                           else "saml-user-attribute-mapper"),
        "consentRequired": False,
        "config": {"attribute.name": name, "attribute.nameformat": "Basic",
                   "friendly.name": name, "user.attribute": source},
    }


class FilterModule:
    def filters(self):
        return {"saml_mapper": saml_mapper}
