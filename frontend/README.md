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
| `src/App.jsx` | Routes; `ProtectedRoute` redirects to `/login` when there is no token |
| `src/components/Layout.jsx` | Sidebar and page shell |
| `src/pages/` | One component per screen, each with its own CSS module |
| `src/utils/api.js` | `apiCall` (JSON) and `apiUpload` (multipart); attach the JWT from `localStorage` |
| `src/styles/variables.css` | Design tokens (colours, radii, shadows) |

## Screen status

| Screen | Route | State |
|---|---|---|
| Login | `/login` | Works |
| Balances (dashboard) | `/dashboard` | UI only: the `/balances/` endpoint doesn't exist yet |
| Add expense | `/expenses/add` | Uses mock participants and doesn't submit; nothing in the navigation links to it |
| Import wizard | `/import` | Upload and report work |
| Review flagged rows | `/import/review` | Lists rows, but "Approve" calls an endpoint that doesn't exist yet |
| Activity, Groups, All expenses | `/activity`, `/groups`, `/expenses` | Placeholders |

The React Compiler is enabled through `@rolldown/plugin-babel` in `vite.config.js`.
