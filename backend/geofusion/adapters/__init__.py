from .hazards import NWSAlerts, USGSEarthquakes, NDBCLatest, NHCStorms, NHCForecast, FIRMSActive, OpenFEMADeclarations
from .aviation import ADSBLol, OpenSky, AviationRouter
from .maritime import AISStream, MarineCadastre
from .geo_static import TigerwebTracts, SVITract, CMSHospitals, Airports, NFHLZones

REGISTRY = {a.info.id: a for a in (NWSAlerts(), USGSEarthquakes(), NDBCLatest(), NHCStorms(), NHCForecast(), FIRMSActive(), OpenFEMADeclarations(), ADSBLol(), OpenSky(),
                                   AISStream(), MarineCadastre(), TigerwebTracts(), SVITract(), CMSHospitals(), Airports(), NFHLZones())}
