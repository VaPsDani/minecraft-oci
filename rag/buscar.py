"""Muestra los 10 fragmentos mas cercanos a cada pregunta (no llama a Claude)."""
import array, os, re, sys
import oci, oracledb
W = "/rag/wallet"; M = oci.generative_ai_inference.models
g = oci.generative_ai_inference.GenerativeAiInferenceClient(
    config={}, signer=oci.auth.signers.InstancePrincipalsSecurityTokenSigner(),
    service_endpoint="https://inference.generativeai.us-ashburn-1.oci.oraclecloud.com")
tns = open(f"{W}/tnsnames.ora").read()
alias = next(a for a in re.findall(r"^(\w+)\s*=", tns, re.M) if a.endswith("_low"))
con = oracledb.connect(user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"], dsn=alias,
                       config_dir=W, wallet_location=W, wallet_password=os.environ["WALLET_PASSWORD"])
for preg in sys.argv[1:]:
    v = g.embed_text(M.EmbedTextDetails(inputs=[preg], serving_mode=M.OnDemandServingMode(model_id="cohere.embed-v4.0"),
        compartment_id=os.environ["COMPARTMENT_OCID"], input_type="SEARCH_QUERY", truncate="END")).data.embeddings[0]
    cur = con.cursor()
    cur.execute("""SELECT source, VECTOR_DISTANCE(embedding, :q, COSINE) d, DBMS_LOB.SUBSTR(chunk, 120, 1)
                   FROM mod_docs ORDER BY d FETCH FIRST 10 ROWS ONLY""", q=array.array("f", v))
    print(f"\n'{preg}'")
    for s, d, t in cur:
        print(f"  {d:.3f}  {s[:42]:42} | {t.replace(chr(10), ' ')[18:100]}")
cur = con.cursor()
cur.execute("SELECT source FROM mod_docs WHERE source LIKE '%mighty%' FETCH FIRST 20 ROWS ONLY")
print("\nPaginas de 'mighty smelting' en la base:", [r[0] for r in cur] or "NINGUNA")
