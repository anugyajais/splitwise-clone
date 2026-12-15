# Frontend

React 19 + Vite 8 single-page app. Setup and how to run it are in the [root README](../README.md#frontend).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Start the dev server with hot reload |
| `npm run build` | Production build into `dist/` |
| `npm run preview` | Serve the production build locally |
| `npm run lint` | ESLint |

## Structure

| Path | Contents |
|---|---|
| `src/App.jsx` | Routes; `ProtectedRoute` sends signed-out visitors to `/login?next=…` |
| `src/components/Layout.jsx` | Sidebar (a top bar on phones) and `useMe()` for the signed-in user |
| `src/components/Common.jsx` | Loading, error and balance display |
| `src/pages/` | Login and sign-up, groups list, account, invite acceptance |
| `src/pages/group/` | A group's tabs: balances, expenses, activity, members, plus the expense and payment forms |
| `src/pages/imports/` | Upload, the four-step review, and the import report |
| `src/utils/api.js` | `apiCall` (JSON) and `apiUpload` (multipart). Reads `VITE_API_URL`, keeps the tokens in `localStorage`, refreshes once on a 401, and otherwise sends the user to `/login`. |
| `src/utils/useApi.js` | Loads a URL and returns `{data, error, status, loading, reload}` |
| `src/utils/money.js` | Split preview using the same largest-remainder rounding as the server |
| `src/styles/` | Design tokens (`variables.css`) and shared classes (`ui.module.css`) |

## Screens

| Screen | Route |
|---|---|
| Log in, sign up | `/login`, `/signup` |
| Accept an invite | `/invite/:token` |
| Groups | `/` |
| Account | `/account` |
| Group balances | `/groups/:id` |
| Expenses and payments | `/groups/:id/expenses`, `…/expenses/new`, `…/expenses/:expenseId/edit`, `…/settle`, `…/settlements/:settlementId/edit` |
| Activity | `/groups/:id/activity` |
| Members and invites | `/groups/:id/members` |
| Imports | `/groups/:id/imports`, `…/imports/:batchId`, `…/imports/:batchId/report` |

The React Compiler is enabled through `@rolldown/plugin-babel` in `vite.config.js`.
