import Joi from 'joi';

const PLACEHOLDER_FRAGMENTS = [
  'replace-with',
  'changeme',
  'change-me',
  'placeholder',
  'development-secret',
  'your-secret',
  'example',
];

function isWeakSecret(secret: unknown): boolean {
  if (typeof secret !== 'string') return true;
  const lowered = secret.toLowerCase();
  if (PLACEHOLDER_FRAGMENTS.some((fragment) => lowered.includes(fragment))) return true;
  return new Set(secret).size < 10;
}

export const envValidationSchema = Joi.object({
  NODE_ENV: Joi.string()
    .valid('development', 'test', 'production')
    .default('development'),
  PORT: Joi.number().port().default(3000),
  API_HOST: Joi.string().default('0.0.0.0'),
  DATABASE_URL: Joi.string().optional(),
  POSTGRES_URL: Joi.string()
    .uri({ scheme: ['postgres', 'postgresql'] })
    .required(),
  ARTEFACT_STORAGE_DIR: Joi.string().default('../../data/artefacts'),
  ARTEFACT_MAX_FILE_SIZE: Joi.number().integer().min(1).default(10_485_760),
  ARTEFACT_MAX_FILES: Joi.number().integer().min(1).max(20).default(10),
  CYBERCHAIN_RPC_URL: Joi.string().allow('').optional(),
  RPC_WEB_ORIGIN: Joi.string().uri({ scheme: ['http', 'https'] }).optional(),
  CYBERCHAIN_CHAIN_ID: Joi.string().allow('').optional(),
  GOVERNANCE_CONTRACT_ADDRESS: Joi.string().allow('').optional(),
  GOVERNANCE_DEPLOYMENT_BLOCK: Joi.number().integer().min(0).default(0),
  VOTE_INDEXER_ENABLED: Joi.boolean().default(true),
  VOTE_INDEXER_INTERVAL_MS: Joi.number().integer().min(5000).default(30000),
  VOTE_INDEXER_BLOCK_RANGE: Joi.number().integer().min(1).default(1000),
  // Verifier pins at head - depth; the governance indexer stops at head - INDEXER_CONFIRMATIONS,
  // which defaults to the same depth so the checkpoint never runs ahead of the verifier's pin.
  VERIFIER_FINALITY_DEPTH: Joi.number().integer().min(0).default(0),
  INDEXER_CONFIRMATIONS: Joi.number().integer().min(0).default(Joi.ref('VERIFIER_FINALITY_DEPTH')),
  // Optional independent CyberChain node: the verifier flags a primary that lags it by more
  // than VERIFIER_MAX_PROVIDER_LAG_BLOCKS or disagrees on the pinned block hash.
  CYBERCHAIN_REFERENCE_RPC_URL: Joi.string().uri({ scheme: ['http', 'https'] }).optional(),
  VERIFIER_MAX_PROVIDER_LAG_BLOCKS: Joi.number().integer().min(0).default(3),
  // D28: 'incremental' resumes each proposal's event scan after the newest stored anchor
  // (validated logs through a block whose hash is re-checked); 'full' scans from creation.
  VERIFIER_SCAN_MODE: Joi.string().valid('full', 'incremental').default('full'),
  VERIFIER_SCAN_ANCHOR_DIR: Joi.string().when('VERIFIER_SCAN_MODE', {
    is: 'incremental',
    then: Joi.required(),
    otherwise: Joi.optional(),
  }),
  DAO_ADMIN_ADDRESS: Joi.string().required(),
  SIGN_MODE: Joi.string().valid('ec-dsa', 'ml-dsa').required(),
  ECDSA_PRIVATE_KEY: Joi.string().required(),
  MLDSA_PUBLIC_KEY: Joi.string().required(),
  MLDSA_LEVEL: Joi.number().valid(44, 65, 87).required(),
  MLDSA_SECRET_KEY: Joi.string().allow('').optional(),
  EXPECTED_SENDER_ADDRESS: Joi.string().required(),
  DEV_AUTH_BYPASS_ENABLED: Joi.boolean().default(false),
  JWT_SECRET: Joi.string().min(32).required(),
  AI_SERVER_URL: Joi.string().uri().optional(),
  AI_SERVER_TOKEN: Joi.string().min(24).optional(),
  DAO_IDENTITY_SIGNING_KEY: Joi.string().hex().length(64).optional(),
}).custom((env, helpers) => {
  // Boot-time production guards (review finding C2). Messages never include secret values.
  if (env.NODE_ENV !== 'production') return env;
  if (env.DEV_AUTH_BYPASS_ENABLED) {
    return helpers.message({
      custom: 'DEV_AUTH_BYPASS_ENABLED must be false when NODE_ENV=production.',
    });
  }
  if (isWeakSecret(env.JWT_SECRET)) {
    return helpers.message({
      custom:
        'JWT_SECRET must be a unique random value when NODE_ENV=production (placeholder or low-entropy secrets are rejected).',
    });
  }
  return env;
});
