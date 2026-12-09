/*
    CityWatch fresh-install deployment entry point.

    Run with SQLCMD Mode enabled in SSMS. Keep this file and both included
    scripts in the same Database directory. This is only for a new, empty
    installation; existing databases require a separately reviewed migration.
    No database deployment has been run as part of this project work.
*/
:on error exit
:r .\01_Database_Schema.sql
:r .\02_Database_Features.sql
