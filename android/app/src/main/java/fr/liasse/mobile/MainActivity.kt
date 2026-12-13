package fr.liasse.mobile

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.core.content.FileProvider
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader

/** Ce que l'écran peut demander au système (choisir ou créer un fichier, partager). */
class Actions(
    val ouvrir: () -> Unit,
    val exporter: () -> Unit,
    val partager: () -> Unit,
    val enregistrerCopie: () -> Unit,
    val exporterTable: () -> Unit,
    val exporterCle: () -> Unit,
    val reprendreCle: () -> Unit,
    val exporterOffice: () -> Unit = {},
    val partagerOffice: () -> Unit = {},
    val exporterTout: () -> Unit = {},
    val partagerTout: () -> Unit = {},
)

class MainActivity : ComponentActivity() {
    val vm: AppVM by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        PDFBoxResourceLoader.init(applicationContext)
        if (savedInstanceState == null) recevoir(intent)
        setContent {
            // plusieurs documents d'un coup (appui long sur un fichier pour en choisir d'autres)
            val ouvrir = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
                if (uris.isNotEmpty()) vm.ouvrir(uris)
            }
            val dossier = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
                uri?.let { vm.exporterTout(it) }
            }
            val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/pdf")) { uri ->
                uri?.let { vm.exporter(it) }
            }
            // Word / Excel / PowerPoint : type du fichier créé choisi au moment de l'export
            val office = rememberLauncherForActivityResult(object : ActivityResultContracts.CreateDocument("*/*") {
                override fun createIntent(context: android.content.Context, input: String) =
                    super.createIntent(context, input).setType(vm.origine?.second?.let { Office.mime(it) } ?: "application/octet-stream")
            }) { uri ->
                uri?.let { vm.exporterOffice(it) }
            }
            val copie = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/pdf")) { uri ->
                uri?.let { vm.enregistrerCopie(it) }
            }
            val table = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { uri ->
                uri?.let { vm.exporterTable(it) }
            }
            val cle = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
                uri?.let { vm.exporterCle(it) }
            }
            val reprendre = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
                uri?.let { vm.reprendreCle(it) }
            }
            LaunchedEffect(vm.aPartager) {
                val fichiers = vm.aPartager
                if (fichiers.isEmpty()) return@LaunchedEffect
                vm.aPartager = emptyList()
                val uris = ArrayList(fichiers.map { FileProvider.getUriForFile(this@MainActivity, "$packageName.fichiers", it) })
                val types = fichiers.map { mimeExport(it) }.distinct()
                val envoi = if (uris.size == 1) Intent(Intent.ACTION_SEND).putExtra(Intent.EXTRA_STREAM, uris[0])
                else Intent(Intent.ACTION_SEND_MULTIPLE).putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
                envoi.type = types.singleOrNull() ?: "*/*"
                envoi.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                val titre = if (uris.size == 1) "Partager le document anonymisé" else "Partager les ${uris.size} documents anonymisés"
                startActivity(Intent.createChooser(envoi, titre))
            }
            ThemeLiasse(vm.ambiance, vm.suivreSysteme) {
                Appli(
                    vm,
                    Actions(
                        ouvrir = { ouvrir.launch(TYPES_ACCEPTES) },
                        exporter = { exporter.launch(vm.nomExport) },
                        partager = { vm.partager() },
                        enregistrerCopie = { copie.launch("${vm.document?.nom ?: "document"}_surligne.pdf") },
                        exporterTable = { table.launch("${vm.document?.nom ?: "document"}_table.csv") },
                        exporterCle = { cle.launch(Cle.NOM) },
                        reprendreCle = { reprendre.launch(arrayOf("application/json", "application/octet-stream", "text/plain")) },
                        exporterOffice = { office.launch(vm.nomExportOffice) },
                        partagerOffice = { vm.partagerOffice() },
                        exporterTout = { dossier.launch(null) },
                        partagerTout = { vm.partagerTout() },
                    ),
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        recevoir(intent)
    }

    /** PDF reçu par « Ouvrir avec » ou « Partager ». */
    private fun recevoir(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND_MULTIPLE) {
            val liste: List<Uri>? = if (Build.VERSION.SDK_INT >= 33) {
                intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
            }
            if (!liste.isNullOrEmpty()) vm.ouvrir(liste)
            return
        }
        val uri: Uri? = when (intent?.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND -> if (Build.VERSION.SDK_INT >= 33) {
                intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableExtra(Intent.EXTRA_STREAM)
            }
            else -> null
        }
        uri?.let { vm.ouvrir(it) }
    }
}

/** Documents proposés à l'ouverture : PDF et formats convertis automatiquement. */
val TYPES_ACCEPTES = arrayOf(
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.presentation",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint",
    "application/rtf", "text/rtf", "text/*", "image/*",
)

/** Type d'un fichier exporté, d'après son extension. */
fun mimeExport(f: java.io.File): String = when (f.extension.lowercase()) {
    "pdf" -> "application/pdf"
    "docx" -> Office.mime(Genre.WORD)
    "xlsx" -> Office.mime(Genre.EXCEL)
    "pptx" -> Office.mime(Genre.POWERPOINT)
    else -> "*/*"
}
