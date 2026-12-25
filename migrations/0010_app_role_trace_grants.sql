-- Grant the application role access to trace objects created in 0007.
-- 0007 created traces/spans without grants, so argus_app got
-- InsufficientPrivilege on /system/costs and the UI's refreshAll rejected,
-- blanking the investigations list for every role.
-- SELECT+INSERT only: WORM immutability triggers already forbid UPDATE/DELETE.

GRANT SELECT, INSERT ON traces TO argus_app;
GRANT SELECT, INSERT ON spans TO argus_app;
