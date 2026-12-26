// A real OpenID Connect server for tests, standing in for the bank's. Everybody may sign in with any password;
// the name decides the role: "reviewer.vera", "approver.paul", "auditor.anna", "nobody.nick".
//   node tools/sign-in-server.mjs PORT CALLBACK_URL CLIENT_ID CLIENT_SECRET
import Provider from 'oidc-provider'

const [port, callback, clientId, clientSecret] = process.argv.slice(2)
const home = new URL('/sign-in', callback).href

const provider = new Provider(`http://localhost:${port}`, {
  clients: [{ client_id: clientId, client_secret: clientSecret, redirect_uris: [callback], post_logout_redirect_uris: [home] }],
  claims: { openid: ['sub'], profile: ['name', 'preferred_username', 'roles'] },
  conformIdTokenClaims: false, // put them into the ID token, as Entra ID does
  pkce: { required: () => true },
  findAccount: (_, id) => {
    const [role, first] = id.split('.')
    return { accountId: id, claims: () => ({ sub: id, name: `${first} Test`, preferred_username: id, roles: [`kyc-${role}`] }) }
  },
})
provider.listen(Number(port), '127.0.0.1', () => console.log('sign-in server ready'))
