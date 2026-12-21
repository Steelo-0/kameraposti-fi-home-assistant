# Kameraposti Home Assistantiin

[Kamerapostin](https://kameraposti.fi) riistakamerat Home Assistantissa: viimeisin kuva, tunnistettu laji ja
tapahtuma automaatioille. *English below.*

## Mitä saat

Jokaisesta kamerasta tulee laite, jossa on

| Entiteetti | Sisältö |
|---|---|
| Viimeisin havainto | Laji suomeksi, esimerkiksi "Hirvi" tai "Mahdollinen hirvi" |
| Varmuus | Tunnistuksen varmuus prosentteina |
| Viimeisin havainto klo | Kuvan ottoaika |
| Viimeisin kuva | Kameran uusin kuva, videosta kansikuva |
| Havainto | Tapahtuma automaatioille: eläin, ihminen tai ajoneuvo |

Kamerat tulevat Kamerapostista omilla nimillään. Lisätty kamera ilmestyy ja poistettu katoaa itsestään.
Arvot palaavat heti Home Assistantin uudelleenkäynnistyksen jälkeen.

Lisäosa vain lukee. Se ei lähetä kotisi tietoja Kamerapostiin eikä tarvitse porttien avaamista.

## Asennus

Tarvitset Kameraposti-tilin, jonka taso sisältää lajintunnistuksen, ja Home Assistantin version 2026.2 tai uudemman.

1. Home Assistantissa: **Asetukset → Marketplace → Lisää linkistä** ja liitä tämän sivun osoite.
   Vanhemmassa versiossa sama tehdään HACSissa: ⋮ → Mukautetut repositoriot.
2. Käynnistä Home Assistant uudelleen.
3. Luo parituskoodi Kamerapostin [Tili-sivulla](https://kameraposti.fi/app/tili), kohdassa Integraatiot.
4. Home Assistantissa: **Asetukset → Laitteet ja palvelut → Lisää integraatio → Kameraposti** ja kirjoita koodi.

Tiliin voi olla yhdistettynä yksi Home Assistant kerrallaan. Uusi paritus korvaa edellisen.

## Ilmoitus puhelimeen

[![Tuo automaatiopohja](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FSteelo-0%2Fkameraposti-fi-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkameraposti_fi%2Filmoita_havainnosta.yaml)

Valmis automaatiopohja lähettää kuvan ja lajin puhelimeen. Valitse puhelin, kamerat ja lajit.

Omassa automaatiossa voit käyttää tapahtumaa `kameraposti_fi_detection`:

```yaml
triggers:
  - trigger: event
    event_type: kameraposti_fi_detection
    event_data:
      species: moose
```

Tapahtuman tiedot: `camera`, `camera_id`, `device_id`, `image_entity`, `kind` (`animal`, `person`, `vehicle`),
`species`, `name`, `certain`, `certainty` (prosentteina), `photo_id` ja `timestamp`. Samasta kuvasta tulee yksi
tapahtuma lajia kohden.

## Jos jokin ei toimi

- **Home Assistant pyytää uutta koodia:** yhteys on poistettu Tili-sivulla tai toinen Home Assistant on yhdistetty tilalle.
- **Yhteys on pois päältä:** lisäosa yhdistää itse uudelleen. Viimeisimmät arvot jäävät näkyviin.
- **Lisäosan poisto** Home Assistantista poistaa samalla sen tunnukset Kamerapostista.

Vikailmoitukseen kannattaa liittää diagnostiikkatiedosto (Laitteet ja palvelut → Kameraposti → ⋮ → Lataa diagnostiikka).
Siinä ei ole tunnuksia, kameroiden nimiä eikä kuvia.

## In English

[Kameraposti](https://kameraposti.fi) trail cameras in Home Assistant: the latest photo, the detected species with its
certainty, and an event for automations. The integration only reads and needs no open ports.

1. **Settings → Marketplace → Add from link**, paste this page's address and restart Home Assistant.
2. Create a pairing code on Kameraposti's [Account page](https://kameraposti.fi/app/tili) under Integrations.
3. **Settings → Devices & services → Add integration → Kameraposti** and enter the code.

You need a Kameraposti plan with species detection and Home Assistant 2026.2 or newer. One Home Assistant can be
connected to an account at a time.

## Lisenssi

MIT
