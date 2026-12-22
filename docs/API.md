# REST API Reference (`/api/v1`)

All private endpoints require `Authorization: Bearer <token>`.

- `GET /health` — Backend status & mode
- `POST /auth/register`, `POST /auth/login`, `POST /auth/recover` — Local auth endpoints
- `GET /me`, `PUT /me`, `POST /learning/reset` — Profile, preferences & learning reset
- `GET /availability`, `PUT /availability` — Weekly availability windows & fixed commitments
- `GET /tasks`, `POST /tasks`, `GET /tasks/{id}`, `PATCH /tasks/{id}`, `DELETE /tasks/{id}`, `POST /tasks/{id}/actions`
- `GET /schedule/daily?date=`, `GET /schedule/weekly?week_start=`, `POST /schedule/proposals`, `GET /schedule/proposals/{id}`, `POST /schedule/proposals/{id}/approve`, `POST /schedule/proposals/{id}/reject`
- `GET /reports/daily?date=`, `GET /reports/weekly?week_start=`, `GET /reports/categories`
- `GET /chat/messages`, `POST /chat/messages`
- `GET /notifications`, `PATCH /notifications/{id}`, `POST /notifications/test`, `POST /notifications/subscriptions`, `DELETE /notifications/subscriptions/{id}`
- `POST /feedback`, `GET /feedback`
- `GET /export`, `DELETE /account`
