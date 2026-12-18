API reference
=============

Client
------

.. autoclass:: arquivo.ArquivoClient
   :members:
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url,
      default_timeout, rate_limit, default_rate, throttle_key, retry_policy,
      logger, error_class, key_env, key_params, key_header, key_required,
      missing_key_message, response_encoding, default_cache_ttl,
      force_user_agent, announce_each_attempt, default_connect_timeout

.. autodata:: arquivo.client.RATE_LIMIT
   :no-value:

.. autodata:: arquivo.client.DEFAULT_REQUESTS_PER_SECOND

.. autodata:: arquivo.client.MAX_RESULTS_CAP

Options
-------

.. autoclass:: arquivo.SearchFilters
   :members:

.. autoclass:: arquivo.ImageFilters
   :members:

.. autoclass:: arquivo.HistoryFilters
   :members:

Data objects and helpers
------------------------

.. autoclass:: arquivo.ArchivedPage
   :members:

.. autofunction:: arquivo.api_timestamp

.. autofunction:: arquivo.parse_timestamp

Exceptions
----------

.. autoexception:: arquivo.ArquivoError
   :show-inheritance:

.. autoexception:: arquivo.ArquivoHTTPError
   :show-inheritance:

.. autoexception:: arquivo.ArquivoNotFoundError
   :show-inheritance:

.. autoexception:: arquivo.ArquivoRateLimitError
   :show-inheritance:

.. autoexception:: arquivo.ArquivoResponseError
   :show-inheritance:

Command line
------------

.. autofunction:: arquivo.cli.main

.. autofunction:: arquivo.cli.cli
