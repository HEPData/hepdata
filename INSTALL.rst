##################
Installation
##################

 * :ref:`options-for-installing`
 * :ref:`running-services-locally`
 * :ref:`running-docker-compose`

.. _options-for-installing:

**********************
Options for installing
**********************

There are two ways to get HEPData running locally: either install and run all the services on your local machine, or
run it via `Docker Compose <https://docs.docker.com/compose/>`__.

Using ``docker-compose`` is the quickest way to get up-and-running. However, it has some disadvantages:
 * It requires more resources on your local machine as it runs several Docker containers.
 * It can be slightly trickier to run commands and debug.
 * The tests take longer to run, particularly the end-to-end tests.

.. _running-services-locally:

************************
Running services locally
************************

Prerequisites
=============

HEPData runs with Python 3.14. It also uses several services, which you will need to install before running HEPData.

These services can be installed using the relevant package manager for your system,
for example, using ``yum`` or ``apt-get`` for Linux or ``brew`` for macOS:

 * `PostgreSQL <http://www.postgresql.org/>`_ (version 16) database server
 * `Redis <http://redis.io/>`_ for caching
 * `OpenSearch <https://opensearch.org/>`_ (version 3.9.0) for indexing and information retrieval. See below for further instructions.
 * `Node.js <https://nodejs.org>`_ (version 18) JavaScript run-time environment and its package manager `npm <https://www.npmjs.com/>`_.

OpenSearch v3.9.0
-----------------

We are currently using OpenSearch v3.9.0. Here, you can find the `download instructions. <https://opensearch.org/downloads/>`_

There are some examples below:

**MacOS**

Install the latest version (currently, v3.9.0) with ``brew install opensearch``.
Alternatively, to install a specific version like v3.9.0 via Homebrew (if the latest version is newer), run:

.. code-block:: console

    $ brew tap homebrew/core --force
    $ brew tap-new opensearch/tap
    $ brew extract --version=3.9.0 opensearch opensearch/tap
    $ brew install opensearch/tap/opensearch@3.9.0
    $ brew services restart opensearch/tap/opensearch@3.9.0

**Linux**

You can see the tarball instructions on the OpenSearch installation `webpage. <https://docs.opensearch.org/docs/3.9/install-and-configure/install-opensearch/tar/>`_

To execute, run these commands within the extracted folder.

.. code-block:: console

    $ export OPENSEARCH_INITIAL_ADMIN_PASSWORD=<custom-admin-password>
    $ ./opensearch-tar-install.sh -E "plugins.security.disabled=true"

The custom admin password is required for OpenSearch 2.12 or greater.  The requirements for ``<custom-admin-password>``
are "a minimum 8 character password and must contain at least one uppercase letter, one lowercase letter, one digit,
and one special character that is strong".

**Docker**

Alternatively, run OpenSearch after `installing Docker <https://docs.docker.com/install/>`_ with:

.. code-block:: console

    $ docker pull opensearchproject/opensearch:3.9.0
    $ docker run -d -p 9200:9200 -p 9600:9600 -e "discovery.type=single-node" -e "plugins.security.disabled=true" -e "OPENSEARCH_INITIAL_ADMIN_PASSWORD=<custom-admin-password>" opensearchproject/opensearch:3.9.0

You can test that the container is running with:

.. code-block:: console

    $ curl http://localhost:9200 -ku admin:<custom-admin-password>

.. _installation:

Installation
============

Python
------

The HEPData code is only compatible with Python 3.14 (not Python 2 or other 3.x versions).

There are instructions for installing with ``pip`` or ``uv`` below to set up a Python 3.14 virtual environment and install the required Python packages.

**Using pip**

First install all requirements in a Python virtual environment.
The instructions below use the Python module `venv <https://docs.python.org/3/library/venv.html>`_ directly
with a target directory also called ``venv`` (change it if you prefer).

.. code-block:: console

   $ git clone https://github.com/HEPData/hepdata.git
   $ cd hepdata
   $ python3.14 -m venv venv
   $ source venv/bin/activate
   (venv)$ pip install --upgrade pip
   (venv)$ pip install -e ".[all]" --upgrade -r requirements.txt

**Using uv**

If you prefer to use `uv <https://docs.astral.sh/uv/>`_, first install it by following their
`installation instructions <https://docs.astral.sh/uv/getting-started/installation/>`_ (if required).
Then follow the instructions below to clone the repository, create a virtual environment with Python 3.14, and then install the required packages.

You may change the target directory for the virtual environment (currently ``venv``) if you prefer. For example: ``uv venv virtualenv``.

.. code-block:: console

   $ git clone https://github.com/HEPData/hepdata.git
   $ cd hepdata
   $ uv venv venv --python 3.14
   $ source venv/bin/activate
   $ uv pip install -e ".[all]" --upgrade -r requirements.txt

Check PyYAML
------------

Check that PyYAML has been installed with LibYAML bindings:

.. code-block:: console

   (venv)$ python -c "from yaml import CSafeLoader"

If LibYAML is already installed (e.g. ``brew install libyaml``) but ``CSafeLoader`` cannot be imported, you may need to
reinstall PyYAML to ensure it's built with LibYAML bindings, e.g. on an M1 MacBook:

.. code-block:: console

   (venv)$ LDFLAGS="-L$(brew --prefix)/lib" CFLAGS="-I$(brew --prefix)/include" pip install --global-option="--with-libyaml" --force pyyaml==5.4.1

Environment variables
---------------------

The next lines set environment variables to switch Flask to run in development mode,
and turns on ``RemovedIn20Warning`` deprecation warnings for SQLAlchemy 1.4.
You may want to set these automatically in your bash or zsh profile.

.. code-block:: console

   (venv)$ export FLASK_ENV=development
   (venv)$ export FLASK_DEBUG=1
   (venv)$ export SQLALCHEMY_WARN_20=1

Use of config_local.py
----------------------

The ``hepdata/config.py`` contains default configuration options, which often need to be overridden in a local instance.
For example, DOI minting should be switched off in a non-production instance, otherwise finalising a new record will
give an error message due to a lack of DataCite authorisation credentials.
Rather than edit ``hepdata/config.py``, it is more convenient to define custom options in a separate file
``hepdata/config_local.py`` that will be ignored by Git.  For example, to switch off email, DOI minting, Twitter,
use a local converter URL, and specify custom temporary and data directories:

.. code-block:: python

   SERVER_NAME = "localhost:5000"
   SITE_URL = "http://" + SERVER_NAME
   TESTING = True
   NO_DOI_MINTING = True
   USE_TWITTER = False
   CFG_CONVERTER_URL = 'http://localhost:5500'
   CFG_TMPDIR = '/Users/watt/tmp/hepdata/tmp'
   CFG_DATADIR = '/Users/watt/tmp/hepdata/data'

An example file ``hepdata/config_local.local.py`` is provided, which can be copied to ``hepdata/config_local.py``.
Replace the CFG_TMPDIR and CFG_DATADIR directory values with a suitable path for your system.

With ``TESTING=True`` emails will be output to the terminal, but links are suppressed preventing some functionality
such as clicking on confirmation links when a new user is created (see
`HEPData/hepdata#493 <https://github.com/HEPData/hepdata/issues/493>`_).
With ``TESTING=False`` you will need to configure an SMTP server to send emails such as
`SMTP2GO <https://www.smtp2go.com>`_ that offers a free plan with a limit of 1000 emails/month.
An alternative is to install `Mailpit <https://mailpit.axllent.org/>`_ (e.g. ``brew install mailpit`` followed by
``brew services start mailpit`` on macOS) where you just need to add these lines to ``hepdata/config_local.py``:

.. code-block:: python

   MAIL_SERVER = '127.0.0.1'
   MAIL_PORT = 1025

The Mailpit web UI can then be accessed from http://localhost:8025 .

JavaScript
----------

Next, build assets using webpack (via `invenio-assets <https://invenio-assets.readthedocs.io/en/latest/>`_).

.. code-block:: console

   (hepdata)$ ./scripts/clean_assets.sh

Celery
------

Run Celery and ensure the redis-server service is running (-B runs celery beat):

.. code-block:: console

   (hepdata)$ celery -A hepdata.celery worker -l info -E -B -Q celery,priority,datacite

On macOS, you might need to remove the ``-B`` option and also add an option ``-P solo`` to use a solo pool and avoid errors related to forking.

PostgreSQL
----------

See `YUM Installation <https://wiki.postgresql.org/wiki/YUM_Installation>`_ and
`First steps <https://wiki.postgresql.org/wiki/First_steps>`_.  On Linux you might need ``sudo su - postgres`` before
executing the steps below.  On macOS you can install with ``brew install postgresql@16``.

.. code-block:: console

   $ createuser hepdata --createdb --pwprompt
   Enter password for new role: hepdata
   Enter it again: hepdata
   $ createdb hepdata -O hepdata
   $ createdb hepdata_test -O hepdata

Next, create the database and database tables.
Also create a user and populate the database with some records.
Make sure that Celery is running before proceeding further.
Pass an email address and any password as an argument to the script:

.. code-block:: console

   (hepdata)$ ./scripts/initialise_db.sh your@email.com password

Inspect the ``hepdata`` database from the command line as the ``hepdata`` user and add email confirmation:

.. code-block:: console

   $ psql hepdata -U hepdata -h localhost
   Password for user hepdata: hepdata

   hepdata=> select publication_recid, inspire_id, last_updated from hepsubmission order by publication_recid;
    publication_recid | inspire_id |    last_updated
   -------------------+------------+---------------------
                    1 | 1245023    | 2013-12-17 10:35:06
                    2 | 1283842    | 2014-08-11 17:25:55
                    3 | 1311487    | 2016-02-12 18:45:16
                   58 | 1299143    | 2014-08-05 17:55:54
   (4 rows)

Set email confirmation for the test user within the database.

.. code-block:: console

   hepdata=> update accounts_user set confirmed_at=NOW() where id=1;
   UPDATE 1

If you're having problems with access permissions to the database (on Linux), a simple solution is to edit the
PostgreSQL Client Authentication Configuration File (e.g. ``/var/lib/pgsql/16/data/pg_hba.conf``) to
``trust`` local and IPv4/IPv6 connections (instead of ``peer`` or ``ident``), then restart the PostgreSQL
server (e.g. ``sudo systemctl restart postgresql-16``).

Recreate the OpenSearch index
-----------------------------

You may need to recreate the OpenSearch data, for example, after switching to a new OpenSearch instance.

.. code-block:: console

   (hepdata) $ hepdata utils reindex -rc True

Run a local development server
------------------------------

Now start the HEPData web application in debug mode:

.. code-block:: console

   (hepdata)$ hepdata run --debugger --reload

Then open your preferred web browser (Chrome, Firefox, Safari, etc.) at http://localhost:5000/ .

On macOS Monterey (and later) you might find that ControlCenter is already listening to port 5000
(check with ``lsof -i -P | grep 5000``).  If this is the case,
`turn off AirPlay Receiver <https://support.apple.com/en-gb/guide/mac-help/mchl15c9e4b5/12.0/mac/12.0>`_.


.. _running-the-tests:


Running the tests
-----------------

Some of the tests run using `Selenium <https://selenium.dev>`_ on `Sauce Labs <https://saucelabs.com>`_.
Note that some of the end-to-end tests currently fail when run individually rather than all together.
On macOS, the end-to-end live server runs in a background thread to avoid unsafe process forks.
If you have a local development server running, shut it down before running the tests.

To run the tests locally you have several options:

The full pytest suite, including end-to-end tests, can be run with ``pytest tests`` or
``./run-tests.sh`` once Selenium or Sauce Labs is set up.

The ``strict_endpoints_test`` marker is used for tests that exercise external analyses
endpoints in a strict mode. These tests can fail when an external endpoint is down or
returns unexpected data, even if there is no HEPData regression.

If you want to split the non-e2e suite locally in the same way as GitHub Actions CI,
the following examples show how to include or exclude the ``strict_endpoints_test``
marker:

.. code-block:: console

   # Exclude strict endpoint checks from the non-e2e suite
   (venv)$ pytest tests --ignore=tests/e2e -m "not strict_endpoints_test"

   # Run only the strict endpoint checks from the non-e2e suite
   (venv)$ pytest tests --ignore=tests/e2e -m "strict_endpoints_test"

   # Run the full non-e2e suite, including both groups
   (venv)$ pytest tests --ignore=tests/e2e

   # Run the full test suite, including end-to-end tests
   (venv)$ pytest tests

1. Run a Sauce Connect tunnel (recommended).  This is used by GitHub Actions CI.
    1. Create a Sauce Labs account, or ask for the HEPData account details.
    2. Log into Sauce Labs, and go to the "Tunnel Proxies" page.
    3. Follow the instructions there to `install Sauce Connect <https://docs.saucelabs.com/secure-connections/sauce-connect-5/installation/>`_.
    4. Create the variables ``SAUCE_USERNAME`` and ``SAUCE_ACCESS_KEY`` in your local environment (and add them to your
       bash or zsh profile).  Also set ``SAUCE_REGION=eu-central``, ``SAUCE_TUNNEL_NAME=${SAUCE_USERNAME}_tunnel_name`` and ``SAUCE_PROXY_LOCALHOST=direct``.
    5. Start a tunnel with the command ``sc run`` and wait for the message "Sauce Connect is up, you may start your tests".

2. Run Selenium locally using ChromeDriver.  (Some tests are currently failing with this method.)
    1. Install `ChromeDriver <https://chromedriver.chromium.org>`_
       (matched to your version of `Chrome <https://www.google.com/chrome/>`_).
    2. Include ``RUN_SELENIUM_LOCALLY = True`` in your ``hepdata/config_local.py`` file.
    3. You might need to close Chrome before running the end-to-end tests.

3. Omit the end-to-end tests when running locally by running ``pytest tests --ignore=tests/e2e``
   instead of ``run-tests.sh``.  Add ``-m "not strict_endpoints_test"`` if you also want to skip the strict
   external endpoint checks.


Once you have set up Selenium or Sauce Labs, you can run the tests using:

.. code-block:: console

   (venv)$ ./run-tests.sh

Note that the end-to-end tests require the converter (specified by ``CFG_CONVERTER_URL``) to be running.


NOTE: To test changes to `ci.yml <https://github.com/HEPData/hepdata/blob/main/.github/workflows/ci.yml>`_ locally,
you can use `act <https://github.com/nektos/act>`_.  A ``.secrets`` file should be created in the project root
directory with the variables ``SAUCE_USERNAME`` and ``SAUCE_ACCESS_KEY`` set in order to run the end-to-end tests.
Only one ``matrix`` configuration will be used to avoid problem with conflicting ports.  Running ``act -n`` is useful
for dryrun mode.


Building the docs
-----------------

If any changes were to be made to the installation docs, to check docs can be locally built use:

.. code-block:: console

   (venv)$ cd docs
   (venv)$ make html
   (venv)$ open _build/html/index.html


Docker for hepdata-converter-ws
-------------------------------

To get the file conversion working from the web application (such as automatic conversion from ``.oldhepdata`` format),
you can use the default ``CFG_CONVERTER_URL = https://converter.hepdata.net`` even outside the CERN network.
Alternatively, after `installing Docker <https://docs.docker.com/install/>`_, you can run a local Docker container:

.. code-block:: console

   docker pull hepdata/hepdata-converter-ws
   docker run --restart=always -d --name=hepdata_converter -p 0.0.0.0:5500:5000 hepdata/hepdata-converter-ws hepdata-converter-ws

then specify ``CFG_CONVERTER_URL = 'http://localhost:5500'`` in ``hepdata/config_local.py`` (see above).
On macOS using Docker Desktop, you should ensure that the "Use Rosetta for x86_64/amd64 emulation on Apple Silicon" option
is selected for the Apple Virtualization framework in the Settings.  Also add ``export DOCKER_DEFAULT_PLATFORM=linux/amd64``
to your bash or zsh profile.


.. _running-docker-compose:

**************************
Running via docker-compose
**************************

The Dockerfile is used by GitHub Actions CI to build a Docker image and push to DockerHub ready for deployment in production
on the Kubernetes cluster at CERN.

For local development you can use the ``docker-compose.yml`` file to run the HEPData Docker image and its required services.

First, ensure you have installed `Docker <https://docs.docker.com/install/>`_ and `Docker Compose <https://docs.docker.com/compose/install/>`_.

Copy the file ``config_local.docker_compose.py`` to ``config_local.py``.

In order to run the tests via Sauce Labs, ensure you have the variables ``$SAUCE_USERNAME`` and ``$SAUCE_ACCESS_KEY``
set in your environment (see :ref:`running-the-tests`) **before** starting the containers.

Add ``export OPENSEARCH_INITIAL_ADMIN_PASSWORD=<custom-admin-password>`` to your bash or zsh profile for OpenSearch.

If using an M1 MacBook, also add ``export SAUCE_OS=linux.aarch64`` to your bash or zsh profile. This is necessary to
download the correct `Sauce Connect Proxy
<https://docs.saucelabs.com/secure-connections/sauce-connect-5/installation/>`_
client.

Start the containers:

.. code-block:: console

   $ docker-compose up

(This starts containers for all the 6 necessary services. See :ref:`docker-compose-tips` if you only want to run some containers.)

In another terminal, initialise the database:

.. code-block:: console

   $ docker-compose exec web bash -c "hepdata utils reindex -rc True"  # ignore error "hepsubmission" does not exist
   $ docker-compose exec web bash -c "mkdir -p /code/tmp; ./scripts/initialise_db.sh your@email.com password"
   $ docker-compose exec db bash -c "psql hepdata -U hepdata -c 'update accounts_user set confirmed_at=NOW() where id=1;'"

Now open http://localhost:5000/ and HEPData should be up and running. (It may take a few minutes for Celery to process
the sample records.)

To run the tests:

.. code-block:: console

   $ docker-compose exec web bash -c "/usr/local/var/sauce-connect-5.5.1_${SAUCE_OS:-linux.x86_64}/sc -u $SAUCE_USERNAME -k $SAUCE_ACCESS_KEY --region eu-central -i ${SAUCE_USERNAME}_tunnel_name --proxy-localhost direct & ./run-tests.sh"

.. _docker-compose-tips:

Tips
====

* If you see errors about ports already being allocated, ensure you're not running any of the services another way (e.g. hepdata-converter via Docker).
* If you want to run just some of the containers, specify their names in the ``docker-compose`` command. For example, to just run the web server, database and OpenSearch, run:

  .. code-block:: console

    $ docker-compose up web db os

  See ``docker-compose.yml`` for the names of each service. Running a subset of containers could be useful in the following cases:

   * You want to use the live converter service, i.e.  ``CFG_CONVERTER_URL = 'https://converter.hepdata.net'`` instead of running the converter locally.
   * You want to run the container for the web service by pulling an image from Docker Hub instead of building an image locally.
   * You want to run containers for all services apart from web (and maybe converter) then use a non-Docker web service.

  If using Docker Desktop, you need to use ``host.docker.internal`` instead of ``localhost`` when `connecting from a
  container to a service on the host <https://docs.docker.com/desktop/networking/#use-cases-and-workarounds-for-all-platforms>`_.

* To run the containers in the background, run:

  .. code-block:: console

     $ docker-compose up -d

  To see the logs you can then run:

  .. code-block:: console

     $ docker-compose logs

* To run a command on a container, run the following (replacing <container_name> with the name of the container as in ``docker-compose.yml``, e.g. ``web``):

  .. code-block:: console

    $ docker-compose exec <container_name> bash -c "<command>"

* If you need to run several commands, run the following to get a bash shell on the container:

  .. code-block:: console

     $ docker-compose exec <container_name> bash

* If you switch between using ``docker-compose`` and individual services, you may get an error when running the tests about an import file mismatch. To resolve this, run:

  .. code-block:: console

     $ find . -name '*.pyc' -delete
