"""SmartDine Django configuration package."""

try:
    import pymysql

    # Use PyMySQL when available so Windows environments work without C++ build tools.
    pymysql.install_as_MySQLdb()
except ImportError:
    # Falls back to native mysqlclient (MySQLdb) if installed.
    pass
