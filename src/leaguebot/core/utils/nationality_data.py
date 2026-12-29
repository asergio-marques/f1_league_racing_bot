"""The nationalities a driver may give, each with its country and the names it is known by.

**One table, `NATIONALITIES`, holds them all**, and what the bot asks of them is built from it:

- `NATIONALITY_LOOKUP`, read through `parse_nationality` in `input_validator`: every accepted name in
  lower case (the adjective, the country and any other name) to the canonical Title-Case adjective
  that is stored, as a signup's nationality (`signup_records.nationality`) when the signup wizard
  reads it, a fake driver's included, and as the driver's (`driver_profiles.nationality`) once that
  signup is approved or a league manager sets it.
- `NATIONALITY_COUNTRIES`, read through `country_for_nationality`: each adjective to the country whose
  flag is drawn for it.

A row names both, so no nationality can be accepted without a country [IMG-ART-032], and every
country is itself a name that is accepted. A nationality is added by adding its row.

**The countries are spelled exactly as `tracks.country` spells them**, which is what lets a British
driver and the British Grand Prix draw one file. That is why "American" gives "United States of
America" and not "United States": the schema baseline seeds the longer form into `tracks`.

**"Other", in any case, is the universal fallback**, stored as "Other" for a driver who stated no
nationality in particular. It is a value and not an absence, and no country: it is carried through
unchanged, so that such a driver draws `other.svg` [IMG-ART-033].

**The table covers the 193 member states of the United Nations, with Palestine and Taiwan beside
them.** Membership is not the test for being here: a driver states the nationality they hold, and is
not served by being told to pick "Other". Three pairs of members share an English adjective, and the
bare one goes to the country it always has, the other gaining an adjective of its own rather than
being drawn with the wrong flag: "Dominican" is the Dominican Republic's and "Dominican (Dominica)"
Dominica's; "Congolese" is Congo's and "Congolese (Kinshasa)" the Democratic Republic's; "Guinean" is
Guinea's and "Bissau-Guinean" Guinea-Bissau's.

Pure: no database, no Discord, no filesystem.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["NATIONALITIES", "NATIONALITY_COUNTRIES", "NATIONALITY_LOOKUP", "country_for_nationality"]


@dataclass(frozen=True)
class Nationality:
    """One nationality: the adjective stored, its country, and what else it is known by, in lower
    case."""

    adjective: str
    country: str
    also: tuple[str, ...]

    @property
    def names(self) -> tuple[str, ...]:
        """Every name it is accepted by, in lower case."""
        return tuple(dict.fromkeys((self.adjective.lower(), self.country.lower(), *self.also)))


def _known(adjective: str, country: str, *also: str) -> Nationality:
    """A row of the table: *adjective*, *country*, and *also* any further name, in lower case."""
    return Nationality(adjective, country, also)


NATIONALITIES: tuple[Nationality, ...] = (
    # ── The universal fallback, which is no country ─────────────────────────
    _known("Other", "Other"),

    # ── A ────────────────────────────────────────────────────────────────────
    _known("Afghan", "Afghanistan"),
    _known("Albanian", "Albania"),
    _known("Algerian", "Algeria"),
    _known("Andorran", "Andorra"),
    _known("Angolan", "Angola"),
    _known("Antiguan", "Antigua and Barbuda", "antigua"),
    _known("Argentine", "Argentina", "argentinian"),
    _known("Armenian", "Armenia"),
    _known("Australian", "Australia"),
    _known("Austrian", "Austria"),
    _known("Azerbaijani", "Azerbaijan"),

    # ── B ────────────────────────────────────────────────────────────────────
    _known("Bahamian", "Bahamas", "the bahamas"),
    _known("Bahraini", "Bahrain"),
    _known("Bangladeshi", "Bangladesh"),
    _known("Barbadian", "Barbados"),
    _known("Belarusian", "Belarus"),
    _known("Belgian", "Belgium"),
    _known("Belizean", "Belize"),
    _known("Beninese", "Benin"),
    _known("Bhutanese", "Bhutan"),
    _known("Bolivian", "Bolivia"),
    _known("Bosnian", "Bosnia and Herzegovina", "bosnia"),
    _known("Botswanan", "Botswana"),
    _known("Brazilian", "Brazil"),
    _known("Bruneian", "Brunei"),
    _known("Bulgarian", "Bulgaria"),
    _known("Burkinabe", "Burkina Faso"),
    _known("Burmese", "Myanmar"),
    _known("Burundian", "Burundi"),

    # ── C ────────────────────────────────────────────────────────────────────
    _known("Cambodian", "Cambodia"),
    _known("Cameroonian", "Cameroon"),
    _known("Canadian", "Canada"),
    _known("Cape Verdean", "Cape Verde"),
    _known("Central African", "Central African Republic"),
    _known("Chadian", "Chad"),
    _known("Chilean", "Chile"),
    _known("Chinese", "China"),
    _known("Colombian", "Colombia"),
    _known("Comorian", "Comoros"),
    _known("Congolese", "Congo", "republic of the congo"),
    _known("Congolese (Kinshasa)", "Democratic Republic of the Congo", "dr congo", "drc"),
    _known("Costa Rican", "Costa Rica"),

    # ── I ────────────────────────────────────────────────────────────────────
    _known("Ivorian", "Ivory Coast", "cote d'ivoire"),

    # ── C ────────────────────────────────────────────────────────────────────
    _known("Croatian", "Croatia", "croat"),
    _known("Cuban", "Cuba"),
    _known("Cypriot", "Cyprus"),
    _known("Czech", "Czechia", "czech republic"),

    # ── D ────────────────────────────────────────────────────────────────────
    _known("Danish", "Denmark", "dane"),
    _known("Djiboutian", "Djibouti"),
    _known("Dominican", "Dominican Republic"),
    _known("Dominican (Dominica)", "Dominica"),

    # ── E ────────────────────────────────────────────────────────────────────
    _known("Ecuadorian", "Ecuador"),
    _known("Egyptian", "Egypt"),

    # ── S ────────────────────────────────────────────────────────────────────
    _known("Salvadoran", "El Salvador"),

    # ── E ────────────────────────────────────────────────────────────────────
    _known("Equatorial Guinean", "Equatorial Guinea"),
    _known("Eritrean", "Eritrea"),
    _known("Estonian", "Estonia"),

    # ── S ────────────────────────────────────────────────────────────────────
    _known("Swazi", "Eswatini", "swaziland"),

    # ── E ────────────────────────────────────────────────────────────────────
    _known("Ethiopian", "Ethiopia"),

    # ── F ────────────────────────────────────────────────────────────────────
    _known("Fijian", "Fiji"),
    _known("Finnish", "Finland", "finn"),
    _known("French", "France"),

    # ── G ────────────────────────────────────────────────────────────────────
    _known("Gabonese", "Gabon"),
    _known("Gambian", "Gambia", "the gambia"),
    _known("Georgian", "Georgia"),
    _known("German", "Germany"),
    _known("Ghanaian", "Ghana"),
    _known("Greek", "Greece"),
    _known("Grenadian", "Grenada"),
    _known("Guatemalan", "Guatemala"),
    _known("Guinean", "Guinea"),

    # ── B ────────────────────────────────────────────────────────────────────
    _known("Bissau-Guinean", "Guinea-Bissau", "guinea-bissauan"),

    # ── G ────────────────────────────────────────────────────────────────────
    _known("Guyanese", "Guyana"),

    # ── H ────────────────────────────────────────────────────────────────────
    _known("Haitian", "Haiti"),
    _known("Honduran", "Honduras"),
    _known("Hungarian", "Hungary"),

    # ── I ────────────────────────────────────────────────────────────────────
    _known("Icelandic", "Iceland"),
    _known("Indian", "India"),
    _known("Indonesian", "Indonesia"),
    _known("Iranian", "Iran"),
    _known("Iraqi", "Iraq"),
    _known("Irish", "Ireland", "republic of ireland"),
    _known("Israeli", "Israel"),
    _known("Italian", "Italy"),

    # ── J ────────────────────────────────────────────────────────────────────
    _known("Jamaican", "Jamaica"),
    _known("Japanese", "Japan"),
    _known("Jordanian", "Jordan"),

    # ── K ────────────────────────────────────────────────────────────────────
    _known("Kazakhstani", "Kazakhstan", "kazakh"),
    _known("Kenyan", "Kenya"),

    # ── I ────────────────────────────────────────────────────────────────────
    _known("I-Kiribati", "Kiribati"),

    # ── N ────────────────────────────────────────────────────────────────────
    _known("North Korean", "North Korea"),

    # ── S ────────────────────────────────────────────────────────────────────
    _known("South Korean", "South Korea", "korean"),

    # ── K ────────────────────────────────────────────────────────────────────
    _known("Kuwaiti", "Kuwait"),
    _known("Kyrgyz", "Kyrgyzstan"),

    # ── L ────────────────────────────────────────────────────────────────────
    _known("Laotian", "Laos", "lao"),
    _known("Latvian", "Latvia"),
    _known("Lebanese", "Lebanon"),

    # ── B ────────────────────────────────────────────────────────────────────
    _known("Basotho", "Lesotho"),

    # ── L ────────────────────────────────────────────────────────────────────
    _known("Liberian", "Liberia"),
    _known("Libyan", "Libya"),
    _known("Liechtensteiner", "Liechtenstein"),
    _known("Lithuanian", "Lithuania"),
    _known("Luxembourger", "Luxembourg"),

    # ── M ────────────────────────────────────────────────────────────────────
    _known("Malagasy", "Madagascar"),
    _known("Malawian", "Malawi"),
    _known("Malaysian", "Malaysia"),
    _known("Maldivian", "Maldives"),
    _known("Malian", "Mali"),
    _known("Maltese", "Malta"),
    _known("Marshallese", "Marshall Islands"),
    _known("Mauritanian", "Mauritania"),
    _known("Mauritian", "Mauritius"),
    _known("Mexican", "Mexico"),
    _known("Micronesian", "Micronesia"),
    _known("Moldovan", "Moldova"),
    _known("Monegasque", "Monaco"),
    _known("Mongolian", "Mongolia"),
    _known("Montenegrin", "Montenegro"),
    _known("Moroccan", "Morocco"),
    _known("Mozambican", "Mozambique"),

    # ── N ────────────────────────────────────────────────────────────────────
    _known("Namibian", "Namibia"),
    _known("Nauruan", "Nauru"),
    _known("Nepali", "Nepal", "nepalese"),

    # ── D ────────────────────────────────────────────────────────────────────
    _known("Dutch", "Netherlands", "the netherlands"),

    # ── N ────────────────────────────────────────────────────────────────────
    _known("New Zealander", "New Zealand"),
    _known("Nicaraguan", "Nicaragua"),
    _known("Nigerien", "Niger"),
    _known("Nigerian", "Nigeria"),

    # ── M ────────────────────────────────────────────────────────────────────
    _known("Macedonian", "North Macedonia", "north macedonian"),

    # ── N ────────────────────────────────────────────────────────────────────
    _known("Norwegian", "Norway"),

    # ── O ────────────────────────────────────────────────────────────────────
    _known("Omani", "Oman"),

    # ── P ────────────────────────────────────────────────────────────────────
    _known("Pakistani", "Pakistan"),
    _known("Palauan", "Palau"),
    _known("Palestinian", "Palestine", "state of palestine"),
    _known("Panamanian", "Panama"),
    _known("Papua New Guinean", "Papua New Guinea"),
    _known("Paraguayan", "Paraguay"),
    _known("Peruvian", "Peru"),

    # ── F ────────────────────────────────────────────────────────────────────
    _known("Filipino", "Philippines", "philippine"),

    # ── P ────────────────────────────────────────────────────────────────────
    _known("Polish", "Poland", "pole"),
    _known("Portuguese", "Portugal"),

    # ── Q ────────────────────────────────────────────────────────────────────
    _known("Qatari", "Qatar"),

    # ── R ────────────────────────────────────────────────────────────────────
    _known("Romanian", "Romania"),
    _known("Russian", "Russia"),
    _known("Rwandan", "Rwanda"),

    # ── S ────────────────────────────────────────────────────────────────────
    _known("Saint Kittsian", "Saint Kitts and Nevis"),
    _known("Saint Lucian", "Saint Lucia"),
    _known("Saint Vincentian", "Saint Vincent and the Grenadines"),
    _known("Samoan", "Samoa"),
    _known("San Marinese", "San Marino"),
    _known("Sao Tomean", "Sao Tome and Principe"),
    _known("Saudi", "Saudi Arabia", "saudi arabian"),
    _known("Senegalese", "Senegal"),
    _known("Serbian", "Serbia"),
    _known("Seychellois", "Seychelles"),
    _known("Sierra Leonean", "Sierra Leone"),
    _known("Singaporean", "Singapore"),
    _known("Slovak", "Slovakia"),
    _known("Slovenian", "Slovenia"),
    _known("Solomon Islander", "Solomon Islands"),
    _known("Somali", "Somalia"),
    _known("South African", "South Africa"),
    _known("South Sudanese", "South Sudan"),
    _known("Spanish", "Spain", "spaniard"),
    _known("Sri Lankan", "Sri Lanka"),
    _known("Sudanese", "Sudan"),
    _known("Surinamese", "Suriname"),
    _known("Swedish", "Sweden", "swede"),
    _known("Swiss", "Switzerland"),
    _known("Syrian", "Syria"),

    # ── T ────────────────────────────────────────────────────────────────────
    _known("Taiwanese", "Taiwan"),
    _known("Tajik", "Tajikistan"),
    _known("Tanzanian", "Tanzania"),
    _known("Thai", "Thailand"),
    _known("Timorese", "Timor-Leste", "east timorese", "east timor"),
    _known("Togolese", "Togo"),
    _known("Tongan", "Tonga"),
    _known("Trinidadian", "Trinidad and Tobago", "trinidadian and tobagonian"),
    _known("Tunisian", "Tunisia"),
    _known("Turkish", "Turkey", "turkiye", "turk"),
    _known("Turkmen", "Turkmenistan"),
    _known("Tuvaluan", "Tuvalu"),

    # ── U ────────────────────────────────────────────────────────────────────
    _known("Ugandan", "Uganda"),
    _known("Ukrainian", "Ukraine"),

    # ── E ────────────────────────────────────────────────────────────────────
    _known("Emirati", "United Arab Emirates", "uae"),

    # ── B ────────────────────────────────────────────────────────────────────
    _known(
        "British", "United Kingdom", "english", "scottish", "welsh", "northern irish",
        "england", "scotland", "wales", "northern ireland",
    ),

    # ── A ────────────────────────────────────────────────────────────────────
    _known("American", "United States of America", "usa", "united states"),

    # ── U ────────────────────────────────────────────────────────────────────
    _known("Uruguayan", "Uruguay"),
    _known("Uzbek", "Uzbekistan"),

    # ── N ────────────────────────────────────────────────────────────────────
    _known("Ni-Vanuatu", "Vanuatu", "vanuatuan"),

    # ── V ────────────────────────────────────────────────────────────────────
    _known("Venezuelan", "Venezuela"),
    _known("Vietnamese", "Vietnam", "viet nam"),

    # ── Y ────────────────────────────────────────────────────────────────────
    _known("Yemeni", "Yemen"),

    # ── Z ────────────────────────────────────────────────────────────────────
    _known("Zambian", "Zambia"),
    _known("Zimbabwean", "Zimbabwe"),
)


#: Every accepted name, in lower case, to the adjective it is stored as.
NATIONALITY_LOOKUP: dict[str, str] = {
    name: nationality.adjective for nationality in NATIONALITIES for name in nationality.names
}

#: Each adjective to its country.
NATIONALITY_COUNTRIES: dict[str, str] = {
    nationality.adjective: nationality.country for nationality in NATIONALITIES
}


def country_for_nationality(nationality: str | None) -> str | None:
    """The country whose flag stands for *nationality*.

    The single point at which a driver's recorded nationality becomes the datum the flag class
    resolves. None, or nothing but spaces, gives None: an absent nationality is not a country and
    seeks no file. "Other" gives "Other", which resolves `other.svg` by the ordinary slug rule.

    A nationality the table does not hold is given back unchanged rather than raised. Nothing the bot
    stores can be one; it is defence against a corrupt record, which then draws the class's fallback
    with a notice instead of failing the whole picture.
    """
    stripped = (nationality or "").strip()
    return NATIONALITY_COUNTRIES.get(stripped, stripped) or None
