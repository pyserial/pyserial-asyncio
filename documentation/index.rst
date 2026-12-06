==================
 pySerial-asyncio
==================

pySerial-asyncio lets `asyncio`_ programs talk to serial ports. It provides an
:class:`asyncio.Transport` for `pySerial`_ ports, so you can use asyncio protocols,
or asyncio streams, with a serial port as you would with a network connection.

.. literalinclude:: ../examples/streams_hello.py
    :language: python
    :pyobject: main

- Works on Linux, macOS, BSD and Windows, with Python 3.11 or later.
- Works with any port pySerial can open, including URLs such as ``loop://``,
  ``socket://`` and ``rfc2217://``.
- Low latency on every platform. Ports with a file descriptor are watched by the event
  loop; all others use a reader thread and a writer thread. There is no polling.
- Flow control: :meth:`~asyncio.WriteTransport.write` never blocks, and protocols are
  paused when too much data is waiting to be sent.
- Fully type annotated.

.. _asyncio: https://docs.python.org/3/library/asyncio.html
.. _pySerial: https://pyserial.readthedocs.io/

Install it from `PyPI <https://pypi.org/project/pyserial-asyncio/>`_::

    pip install pyserial-asyncio

The source code and issue tracker are on `GitHub <https://github.com/pyserial/pyserial-asyncio>`_.

.. toctree::
    :maxdepth: 2
    :caption: Contents

    shortintro
    guide
    examples
    platforms
    api
    migration
    appendix

Indices
=======

* :ref:`genindex`
* :ref:`search`
