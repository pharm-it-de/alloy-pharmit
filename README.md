<div id="top"></div>

<!-- PROJECT SHIELDS -->
<!--
*** I'm using markdown "reference style" links for readability.
*** Reference links are enclosed in brackets [ ] instead of parentheses ( ).
*** See the bottom of this document for the declaration of the reference variables
*** for contributors-url, forks-url, etc. This is an optional, concise syntax you may use.
*** https://www.markdownguide.org/basic-syntax/#reference-style-links
-->
[![Contributors][contributors-shield]][contributors-url]
[![Forks][forks-shield]][forks-url]
[![Stargazers][stars-shield]][stars-url]
[![Issues][issues-shield]][issues-url]



<!-- PROJECT LOGO -->
<br />
<div align="center">

<h3 align="center">Grafana Alloy - Pharm-IT</h3>

  <p align="center">
    Pre-configured Grafana Alloy Agent by Pharm-IT for monitoring use.
    <br />
    <a href="https://grafana.com/docs/alloy/latest/"><strong>Explore the docs »</strong></a>
    <br />
    <a href="https://github.com/pharm-it-de/alloy-pharmit/issues">Report Bug</a>
    ·
    <a href="https://github.com/pharm-it-de/alloy-pharmit/issues">Request Feature</a>
  </p>
</div>



<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
      <ul>
        <li><a href="#built-with">Built With</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
  </ol>
</details>



<!-- ABOUT THE PROJECT -->
## About The Project

This is a pre-configured `Grafana Alloy` agent by Pharm-IT to collect and send Docker container logs to Grafana Loki.

Grafana Alloy is the successor to Promtail and provides a more flexible, component-based architecture for log collection.

<p align="right">(<a href="#top">back to top</a>)</p>



### Built With

* [Grafana Alloy](https://grafana.com/docs/alloy/latest/)

<p align="right">(<a href="#top">back to top</a>)</p>



<!-- GETTING STARTED -->
## Getting Started

**Already collecting Docker logs?** Read the [migration guide](MIGRATION.md) before
updating your checkout or recreating a container. An empty positions volume can
cause Alloy to resend retained logs. The guide covers both Promtail and existing
Alloy installations.

### Installation

For a new host with Docker Engine and Docker Compose, clone this repository
and create a private environment file.

```sh
git clone https://github.com/pharm-it-de/alloy-pharmit.git
cd alloy-pharmit
test ! -e .env && install -m 600 /dev/null .env
```

Set `CLIENT_URL` in `.env` to your Loki push URL, including authentication if
needed. Keep it out of Git and shell history. Anyone with access to the Docker
daemon can read the container environment. Treat the agent as privileged
because it has access to the Docker socket even with a read-only mount.

```sh
docker compose config --quiet
docker compose run --rm --no-deps alloy validate /etc/alloy/config.alloy
docker compose up -d alloy
curl -fsS http://127.0.0.1:12345/-/healthy
```

Alloy reads the retained history of discovered containers on a fresh install.
Keep the Compose project name and the `alloy-data` volume across upgrades.
Removing the volume, including with `docker compose down -v`, removes the
saved read positions. The HTTP port is published on host loopback only.

Run the migration helper tests locally with
`python3 -B -m unittest discover -s tools`. They require no Docker daemon or credentials.

<p align="right">(<a href="#top">back to top</a>)</p>


<!-- CONTACT -->
## Contact

Project Link: [https://github.com/pharm-it-de/alloy-pharmit](https://github.com/pharm-it-de/alloy-pharmit)

<p align="right">(<a href="#top">back to top</a>)</p>


<!-- MARKDOWN LINKS & IMAGES -->
<!-- https://www.markdownguide.org/basic-syntax/#reference-style-links -->
[contributors-shield]: https://img.shields.io/github/contributors/pharm-it-de/alloy-pharmit.svg?style=for-the-badge
[contributors-url]: https://github.com/pharm-it-de/alloy-pharmit/graphs/contributors
[forks-shield]: https://img.shields.io/github/forks/pharm-it-de/alloy-pharmit.svg?style=for-the-badge
[forks-url]: https://github.com/pharm-it-de/alloy-pharmit/network/members
[stars-shield]: https://img.shields.io/github/stars/pharm-it-de/alloy-pharmit.svg?style=for-the-badge
[stars-url]: https://github.com/pharm-it-de/alloy-pharmit/stargazers
[issues-shield]: https://img.shields.io/github/issues/pharm-it-de/alloy-pharmit.svg?style=for-the-badge
[issues-url]: https://github.com/pharm-it-de/alloy-pharmit/issues
[license-shield]: https://img.shields.io/github/license/pharm-it-de/alloy-pharmit.svg?style=for-the-badge
[license-url]: https://github.com/pharm-it-de/alloy-pharmit/blob/master/LICENSE.txt
[linkedin-shield]: https://img.shields.io/badge/-LinkedIn-black.svg?style=for-the-badge&logo=linkedin&colorB=555
[linkedin-url]: https://www.linkedin.com/company/pharm-it-de
