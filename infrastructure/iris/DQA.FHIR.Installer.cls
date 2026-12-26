
Class DQA.FHIR.Installer Extends %RegisteredObject
{

ClassMethod Install() As %Status
{
    NEW $NAMESPACE

    SET ns = "FHIRDEMO"
    SET appKey = "/fhir/r4"
    SET strategy = "HS.FHIRServer.Storage.JsonAdvSQL.InteractionsStrategy"
    SET packages = $LISTBUILD("hl7.fhir.r4.core@4.0.1")
    SET sc = 1

    TRY {
        ZN "HSLIB"

        WRITE "[FHIR INIT] Starting installation",!

        IF '##class(%SYS.Namespace).Exists(ns) {
            WRITE "[FHIR INIT] Creating Foundation namespace",!
            DO ##class(HS.Util.Installer.Foundation).Install(ns)
        }

        FOR attempt=1:1:150 {
            QUIT:##class(%SYS.Namespace).Exists(ns)
            HANG 2
        }

        IF '##class(%SYS.Namespace).Exists(ns) {
            THROW ##class(%Exception.General).%New("Namespace creation timed out")
        }

        ZN ns

        WRITE "[FHIR INIT] Namespace: ",$NAMESPACE,!

        SET exists = ##class(HS.FHIRServer.Installer).CSPAppExists(appKey,.app,.sc)

        IF $SYSTEM.Status.IsError(sc) {
            THROW ##class(%Exception.StatusException).CreateFromStatus(sc)
        }

        IF exists {
            WRITE "[FHIR INIT] Endpoint already exists",!
        } ELSE {
            WRITE "[FHIR INIT] Installing FHIR namespace",!
            DO ##class(HS.FHIRServer.Installer).InstallNamespace()

            WRITE "[FHIR INIT] Installing FHIR endpoint",!
            DO ##class(HS.FHIRServer.Installer).InstallInstance(appKey,strategy,packages)
        }

        SET sc = 1
        SET exists = ##class(HS.FHIRServer.Installer).CSPAppExists(appKey,.app,.sc)

        IF $SYSTEM.Status.IsError(sc) {
            THROW ##class(%Exception.StatusException).CreateFromStatus(sc)
        }

        IF 'exists {
            THROW ##class(%Exception.General).%New("FHIR endpoint was not created")
        }

        WRITE "[FHIR INIT] Installation completed",!

    } CATCH ex {
        SET sc = ex.AsStatus()
        DO $SYSTEM.Status.DisplayError(sc)
    }

    QUIT sc
}

}
