.. PySirix documentation master file, created by
   sphinx-quickstart on Thu Dec 12 10:46:47 2019.
   You can adapt this file completely to your liking, but it should at least
   contain the root `toctree` directive.

Welcome to PySirix's documentation!
===================================

PySirix is the Python SDK for `SirixDB <https://sirix.io>`_, a temporal,
versioned document store for JSON and XML. It supports both synchronous and
asynchronous programs.

Every request this client builds is checked against the REST contract the
SirixDB server publishes at ``GET /openapi.yaml``.
`CONFORMANCE.md <https://github.com/sirixdb/sirix-python-client/blob/master/CONFORMANCE.md>`_
states those requirements with stable IDs and names the test that covers each
one, so the behaviour documented below is behaviour the suite holds in place.

.. toctree::
   :maxdepth: 3
   :caption: Contents:

   pysirix



Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
