from rasd.api.routers import admin, auth, cases, customers, reports, verification

ROUTERS = [auth.router, admin.router, customers.router, cases.router, verification.router, reports.router]
