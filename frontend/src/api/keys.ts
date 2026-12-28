export const keys = {
  library: {
    all: ["library"] as const,
    list: (params: Record<string, unknown>) => ["library", params] as const,
  },
  globalSearch: (term: string) => ["global-search", term] as const,
  boardMap: {
    photos: (board: number) => ["board-map", board, "photos"] as const,
    image: (board: number, image: number) => ["board-map", board, image, "content"] as const,
    markers: (board: number, image: number) => ["board-map", board, image, "markers"] as const,
  },
  repairCatalog: {
    all: ["repair-catalog"] as const,
    list: (path: string, params: Record<string, unknown>) =>
      ["repair-catalog", path, params] as const,
  },
  reports: {
    all: ["reports"] as const,
    dashboard: ["reports", "dashboard"] as const,
    detail: (name: string, params?: Record<string, unknown>) => ["reports", name, params] as const,
    clientConsignment: (params?: Record<string, unknown>) =>
      ["reports", "client-consignment", params] as const,
    cashShift: (params?: Record<string, unknown>) => ["reports", "cash-shift", params] as const,
    loanersOnHand: (params?: Record<string, unknown>) =>
      ["reports", "loaners-on-hand", params] as const,
  },
  loanerItems: {
    all: ["loaner-items"] as const,
    list: (params?: Record<string, unknown>) => ["loaner-items", "list", params] as const,
    detail: (id: number) => ["loaner-items", "detail", id] as const,
  },
  loanerIssues: {
    all: ["loaner-issues"] as const,
  },
  loanerRepairs: {
    all: ["loaner-repairs"] as const,
    list: (params?: Record<string, unknown>) => ["loaner-repairs", "list", params] as const,
    detail: (id: number) => ["loaner-repairs", "detail", id] as const,
  },
  clientReceipts: {
    all: ["client-receipts"] as const,
    list: (params?: Record<string, unknown>) => ["client-receipts", "list", params] as const,
    detail: (id: number) => ["client-receipts", "detail", id] as const,
  },
  equipment: {
    all: ["equipment"] as const,
    list: (path: string, params: Record<string, unknown>) =>
      ["equipment", "list", path, params] as const,
    detail: (path: string, id?: number | null) => ["equipment", "detail", path, id] as const,
  },
  procurement: {
    forecast: (id: number) => ["procurement", "forecast", id] as const,
    all: ["procurement"] as const,
    list: (path: string, params?: Record<string, unknown>) =>
      ["procurement", path, params] as const,
    needs: (part?: number) => ["procurement", "needs", part] as const,
    offers: (part?: number, quantity?: string) =>
      ["procurement", "comparison", part, quantity] as const,
  },
  diagnostics: {
    all: ["diagnostics"] as const,
    order: (order: number) => ["diagnostics", order] as const,
    templates: (order: number) => ["diagnostics", order, "templates"] as const,
    list: (order: number, section: string, page: number, revision?: number) =>
      ["diagnostics", order, section, page, revision] as const,
    versions: (order: number, entry: number, page: number) =>
      ["diagnostics", order, "versions", entry, page] as const,
  },
  quality: {
    protocols: (order: number, page?: number) =>
      page === undefined
        ? (["quality", order, "protocols"] as const)
        : (["quality", order, "protocols", page] as const),
    templates: ["quality", "templates"] as const,
    templatesFor: (order: number) => ["quality", "templates", order] as const,
    cases: ["quality", "cases"] as const,
    caseHistory: (id: number, page: number) => ["quality", "cases", id, "history", page] as const,
    casesList: (params: Record<string, unknown>) => ["quality", "cases", params] as const,
  },
  orders: {
    review: (id: number) => ["orders", id, "review"] as const,
    timeline: (id: number, section: string) =>
      section === "quality"
        ? (["quality", id, "protocols", "timeline"] as const)
        : (["diagnostics", id, "timeline", section] as const),
    all: ["orders"] as const,
    lists: ["orders", "list"] as const,
    boards: ["orders", "board"] as const,
    list: (params?: Record<string, unknown>) => ["orders", "list", params] as const,
    detail: (id: number) => ["orders", "detail", id] as const,
    history: (id: number) => ["orders", id, "history"] as const,
    requirements: (id: number) => ["orders", id, "part-requirements"] as const,
    /** Префикс для списка оплат и инвалидации. */
    paymentsAll: (id: number) => ["orders", id, "payments"] as const,
    payments: (id: number, params?: Record<string, unknown>) =>
      ["orders", id, "payments", params] as const,
    /** Префикс для выдач подмен по заказу. */
    loanersAll: (id: number) => ["orders", id, "loaners"] as const,
    loaners: (id: number, params?: Record<string, unknown>) =>
      ["orders", id, "loaners", params] as const,
    board: (params?: Record<string, unknown>) => ["orders", "board", params] as const,
  },
  cash: {
    all: ["cash"] as const,
    list: (params?: Record<string, unknown>) => ["cash", "list", params] as const,
    detail: (id: number) => ["cash", "detail", id] as const,
  },
  health: ["health"] as const,
  auth: {
    me: ["auth", "me"] as const,
    bootstrap: ["auth", "bootstrap"] as const,
  },
  users: {
    all: ["users"] as const,
    list: (params?: Record<string, unknown>) => ["users", "list", params] as const,
    detail: (id: number) => ["users", "detail", id] as const,
  },
  technicians: {
    all: ["technicians"] as const,
    list: ["technicians", "list"] as const,
  },
  clients: {
    all: ["clients"] as const,
    list: (params?: Record<string, unknown>) => ["clients", "list", params] as const,
    detail: (id: number) => ["clients", "detail", id] as const,
    warehouses: (clientId: number, params?: Record<string, unknown>) =>
      ["clients", clientId, "warehouses", params] as const,
    devices: (clientId: number, params?: Record<string, unknown>) =>
      ["clients", clientId, "devices", params] as const,
    stock: (clientId: number, params?: Record<string, unknown>) =>
      ["clients", clientId, "stock", params] as const,
    stockMovements: (clientId: number, params?: Record<string, unknown>) =>
      ["clients", clientId, "stock", "movements", params] as const,
    /** Префикс для инвалидации остатков/движений клиента. */
    stockAll: (clientId: number) => ["clients", clientId, "stock"] as const,
  },
  warehouses: {
    all: ["warehouses"] as const,
    list: (params?: Record<string, unknown>) => ["warehouses", "list", params] as const,
  },
  devices: {
    all: ["devices"] as const,
    list: (params?: Record<string, unknown>) => ["devices", "list", params] as const,
    detail: (id: number) => ["devices", "detail", id] as const,
  },
  partCategories: {
    all: ["part-categories"] as const,
    list: (params?: Record<string, unknown>) => ["part-categories", "list", params] as const,
    detail: (id: number) => ["part-categories", "detail", id] as const,
  },
  parts: {
    all: ["parts"] as const,
    purchaseOptions: (params: Record<string, string>) =>
      ["parts", "purchase-options", params] as const,
    list: (params?: Record<string, unknown>) => ["parts", "list", params] as const,
    detail: (id: number) => ["parts", "detail", id] as const,
    component: (id: number, includeInactive: boolean) =>
      ["parts", "detail", id, "component", includeInactive] as const,
  },
  componentRegistry: {
    all: ["component-registry"] as const,
    list: (registry: string) => ["component-registry", registry] as const,
    units: ["part-parameter-units"] as const,
  },
  workTypes: {
    all: ["work-types"] as const,
    list: (params?: Record<string, unknown>) => ["work-types", "list", params] as const,
    detail: (id: number) => ["work-types", "detail", id] as const,
  },
  suppliers: {
    all: ["suppliers"] as const,
    list: (params?: Record<string, unknown>) => ["suppliers", "list", params] as const,
    detail: (id: number) => ["suppliers", "detail", id] as const,
  },
  companySettings: {
    all: ["company-settings"] as const,
  },
  storageLocations: {
    all: ["storage-locations"] as const,
    list: (params?: Record<string, unknown>) => ["storage-locations", "list", params] as const,
    detail: (id: number) => ["storage-locations", "detail", id] as const,
    contents: (id: number, page: number) => ["storage-locations", "contents", id, page] as const,
  },
  stock: {
    all: ["stock"] as const,
    list: (params?: Record<string, unknown>) => ["stock", "list", params] as const,
  },
  lots: {
    all: ["lots"] as const,
    list: (params?: Record<string, unknown>) => ["lots", "list", params] as const,
    locations: (id: number) => ["lots", "locations", id] as const,
    detail: (id: number) => ["lots", "detail", id] as const,
    pickPreview: (id: number, params?: Record<string, unknown>) =>
      ["lots", id, "pick-preview", params] as const,
  },
  partLots: {
    list: (partId: number, params?: Record<string, unknown>) =>
      ["parts", partId, "lots", params] as const,
  },
  inventories: {
    all: ["inventories"] as const,
    list: (params?: Record<string, unknown>) => ["inventories", "list", params] as const,
    detail: (id: number) => ["inventories", "detail", id] as const,
    lines: (id: number) => ["inventories", id, "lines"] as const,
  },
  purchases: {
    addresses: (id: number) => ["purchases", id, "addresses"] as const,
    all: ["purchases"] as const,
    list: (params?: Record<string, unknown>) => ["purchases", "list", params] as const,
    detail: (id: number) => ["purchases", "detail", id] as const,
  },
  sales: {
    all: ["sales"] as const,
    list: (params?: Record<string, unknown>) => ["sales", "list", params] as const,
    detail: (id: number) => ["sales", "detail", id] as const,
  },
  supplierOptions: ["entity-select", "supplier"] as const,
  partOptions: ["entity-select", "part"] as const,
  entitySelect: (
    kind: "client" | "part" | "warehouse" | "supplier" | "order",
    search: string,
    params?: Record<string, unknown>,
  ) => ["entity-select", kind, search, params] as const,
  teardowns: {
    all: ["teardowns"] as const,
    list: (params?: Record<string, unknown>) => ["teardowns", "list", params] as const,
    detail: (id: number) => ["teardowns", "detail", id] as const,
    allocationPreview: (id: number) => ["teardowns", id, "allocation-preview"] as const,
  },
  printing: {
    layouts: ["shared-layouts"] as const,
    all: ["printing"] as const,
    jobsAll: ["printing", "jobs"] as const,
    jobs: (params?: Record<string, unknown>) => ["printing", "jobs", "list", params] as const,
    job: (id: number) => ["printing", "jobs", "detail", id] as const,
    preview: (template: string, objectId: number) =>
      ["printing", "preview", template, objectId] as const,
    partLabel: (partId: number, lines: readonly unknown[]) =>
      ["printing", "part-label", partId, lines] as const,
    printer: ["printing", "printer"] as const,
    documentPrinter: ["printing", "document-printer"] as const,
  },
  /** PDF печатные формы (слой 13). Blob не кешируем в Query — ключи для единообразия фабрики. */
  documents: {
    all: ["documents"] as const,
    pdf: (type: string, id: number, params?: Record<string, unknown>) =>
      ["documents", "pdf", type, id, params] as const,
  },
};
