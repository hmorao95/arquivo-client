API reference
=============

Client
------

.. autoclass:: arquivo.ArquivoClient
   :members:
   :show-inheritance:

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

.. autofunction:: arquivo.__main__.main

.. autofunction:: arquivo.__main__.cli
