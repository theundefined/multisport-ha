[Read in English](#english-version)

# Integracja MultiSport z Home Assistant

To jest niestandardowy komponent dla Home Assistant do integracji z platformą MultiSport.

## Funkcje

- Wyświetlanie pozostałych wizyt dla Twojej karty MultiSport.
- Wyświetlanie historii wejść na kartę.
- Wyświetlanie informacji o powiązanych kartach i użytkownikach.

## Instalacja

Ta integracja może być zainstalowana przez HACS (Home Assistant Community Store).

### Instalacja przez HACS

1.  Otwórz HACS w interfejsie Home Assistant.
2.  Przejdź do "Integrations".
3.  Kliknij trzy kropki w prawym górnym rogu i wybierz "Custom repositories".
4.  Dodaj ten adres URL repozytorium (`https://github.com/TheUndefined/multisport-ha`) jako typ "Integration".
5.  Wyszukaj "MultiSport" w HACS i zainstaluj.
6.  Zrestartuj Home Assistant.
7.  Przejdź do "Configuration" -> "Integrations" -> "Add Integration" i wyszukaj "MultiSport".

## Konfiguracja

Integracja wymaga nazwy użytkownika i hasła do MultiSport.

W opcjach integracji możesz zmienić częstotliwość odświeżania (domyślnie co 60 minut, minimum 1). Usługa `multisport.force_update` od razu odświeża wszystkie skonfigurowane konta.

Gdy MultiSport odrzuci zapisane hasło (np. po jego zmianie), Home Assistant poprosi o nowe. Do tego czasu integracja nie loguje się ponownie, aby nie zablokować konta. Przy awarii serwera encje są niedostępne, a integracja ponawia próby sama.

Wymagany jest Home Assistant 2024.12 lub nowszy.

## Wsparcie

Jeśli masz jakiekolwiek problemy, otwórz zgłoszenie w repozytorium GitHub.

## Licencja

Ten projekt jest objęty licencją MIT.

---

# MultiSport Home Assistant Integration

<a name="english-version"></a>
[Przeczytaj po polsku](#)

This is a custom component for Home Assistant to integrate with the MultiSport platform.

## Features

- Display remaining visits for your MultiSport card.
- Display card entry history.
- Display information about related cards and users.

## Installation

This integration can be installed via HACS (Home Assistant Community Store).

### HACS Installation

1.  Open HACS in your Home Assistant frontend.
2.  Go to "Integrations".
3.  Click the three dots in the top right corner and select "Custom repositories".
4.  Add this repository URL (`https://github.com/TheUndefined/multisport-ha`) as a "Integration" type.
5.  Search for "MultiSport" in HACS and install it.
6.  Restart Home Assistant.
7.  Go to "Configuration" -> "Integrations" -> "Add Integration" and search for "MultiSport".

## Configuration

The integration requires your MultiSport username and password.

In the integration's options you can change the update interval (60 minutes by default, at least 1). The `multisport.force_update` service updates all configured accounts at once.

When MultiSport rejects the saved password (e.g. after you change it), Home Assistant asks for the new one. Until then the integration doesn't log in again, so that the account doesn't get locked. When the server is down, entities are unavailable and the integration keeps retrying by itself.

Home Assistant 2024.12 or newer is required.

## Support

If you have any issues, please open an issue on the GitHub repository.

## License

This project is licensed under the MIT License.